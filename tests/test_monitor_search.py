"""Provider contracts use controlled HTTP responses, never paid/live searches."""
import json
import unittest
from urllib.parse import parse_qs, urlencode, urlsplit

from imagedetector.monitor_search import (ENGINE_IDS, ProviderRegistry, manual_search_url,
                                          normalize_result_url, validate_provider_config)
from imagedetector.net import FetchError, FetchResponse, RobotsDenied


class Responses:
    def __init__(self, *values):
        self.values = list(values)
        self.calls = []

    def fetch(self, url, **kwargs):
        self.calls.append((url, kwargs))
        value = self.values.pop(0)
        if isinstance(value, Exception):
            raise value
        data = value.encode() if isinstance(value, str) else json.dumps(value).encode()
        return FetchResponse(data, url, 200, {})


class SearchProviderTests(unittest.TestCase):
    def test_catalog_reports_missing_keys_without_claiming_coverage(self):
        fetcher = Responses()
        registry = ProviderRegistry(fetcher=fetcher)
        rows = registry.catalog()
        self.assertEqual({row['id'] for row in rows}, set(ENGINE_IDS))
        self.assertEqual({row['id'] for row in rows if row['available']}, {'duckduckgo'})
        missing = registry.search('google', 'Example Model')
        self.assertEqual(missing['status'], 'unavailable')
        self.assertIn('credentials', missing['error'])
        self.assertEqual(fetcher.calls, [])
        self.assertIn('unofficial', next(row for row in rows if row['id']=='duckduckgo')['provider'])

    def test_configuration_validation_and_public_masking(self):
        config = validate_provider_config({'serpapi_key':' private-secret '}, {'brave_key':'brave-secret'})
        self.assertEqual(config, {'serpapi_key':'private-secret','brave_key':'brave-secret'})
        registry = ProviderRegistry(config)
        self.assertEqual(registry.public_configuration(), {'serpapi_key_configured':True,'brave_key_configured':True})
        self.assertNotIn('private-secret', json.dumps(registry.catalog()))
        self.assertNotIn('brave-secret', json.dumps(registry.public_configuration()))
        for value in ({'cookie':'forbidden'}, {'brave_key':123}, {'brave_key':'line\nbreak'}, {'serpapi_key':'x'*1025}):
            with self.subTest(value=value), self.assertRaises(ValueError):
                validate_provider_config(value)

    def test_dynamic_keys_apply_to_next_search_without_stale_registry(self):
        current = {}
        responses = Responses({'organic_results':[]}, {'organic_results':[]})
        registry = ProviderRegistry(lambda: current, responses)
        self.assertEqual(registry.search('google','sample')['status'],'unavailable')
        current['serpapi_key'] = 'first-key'
        self.assertEqual(registry.search('google','sample')['status'],'completed')
        current['serpapi_key'] = 'second-key'
        self.assertEqual(registry.search('google','sample')['status'],'completed')
        keys = [parse_qs(urlsplit(url).query)['api_key'][0] for url,_ in responses.calls]
        self.assertEqual(keys,['first-key','second-key'])

    def test_serpapi_engine_specific_query_names_and_naver_web_results(self):
        for engine, parameter in [('google','q'),('bing','q'),('yahoo','p'),('yandex','text'),('baidu','q'),('naver','query')]:
            with self.subTest(engine=engine):
                field = 'web_results' if engine=='naver' else 'organic_results'
                fetcher = Responses({'search_metadata':{'status':'Success'},field:[{'link':'https://example.com/post?id=42&utm_source=test','title':'<b>Example</b> &amp; Title','snippet':'One <strong>mention</strong>.'}]})
                result = ProviderRegistry({'serpapi_key':'secret'},fetcher).search(engine,'"Example Model"')
                self.assertEqual(result['status'],'completed',result)
                self.assertEqual(result['results'],[{'url':'https://example.com/post?id=42','title':'Example & Title','snippet':'One mention.'}])
                url, options = fetcher.calls[0]
                params=parse_qs(urlsplit(url).query)
                self.assertEqual(params[parameter],['"Example Model"'])
                self.assertEqual(params['engine'],[engine])
                self.assertEqual(options['max_redirects'],0)
                self.assertFalse(options['honor_robots'])
                if engine=='naver':
                    self.assertEqual(params['where'],['web'])

    def test_serpapi_empty_success_differs_from_invalid_or_pending_response(self):
        registry = ProviderRegistry({'serpapi_key':'secret'}, Responses({'organic_results':[]}))
        self.assertEqual(registry.search('google','sample')['status'],'completed')
        for payload in ({'search_metadata':{'status':'Processing'}},{'organic_results':'bad'},{'organic_results':[123]}, {'organic_results':[{'link':'http://127.0.0.1/private'}]}, '<html>challenge</html>'):
            with self.subTest(payload=payload):
                result=ProviderRegistry({'serpapi_key':'secret'},Responses(payload)).search('google','sample')
                self.assertEqual(result['status'],'error')
                self.assertEqual(result['results'],[])

    def test_brave_uses_header_and_bounded_first_page(self):
        fetcher=Responses({'web':{'results':[{'url':'https://example.org/a','title':'Title','description':'Description'}]}})
        result=ProviderRegistry({'brave_key':'only-in-header'},fetcher).search('brave','sample',limit=7)
        self.assertEqual(result['status'],'completed',result)
        url,kwargs=fetcher.calls[0]
        self.assertNotIn('only-in-header',url)
        self.assertEqual(kwargs['headers']['X-Subscription-Token'],'only-in-header')
        self.assertEqual(kwargs['max_redirects'],0)
        self.assertEqual(parse_qs(urlsplit(url).query)['count'],['7'])
        self.assertEqual(result['results'][0]['snippet'],'Description')

    def test_brave_error_and_missing_results_are_not_empty_success(self):
        for payload in ({'error':{'detail':'Invalid token'}},{'query':{'original':'sample'}},{'web':{'results':{}}},{'web':{'results':[False]}}):
            with self.subTest(payload=payload):
                result=ProviderRegistry({'brave_key':'secret'},Responses(payload)).search('brave','sample')
                self.assertEqual(result['status'],'error',result)

    def test_duck_html_extracts_title_snippet_and_unwraps_result_link(self):
        target='https://example.com/post?id=22&utm_campaign=ad#comment-9'
        redirect='//duckduckgo.com/l/?'+urlencode({'uddg':target})
        html=f'<div class="result"><h2><a class="result__a" href="{redirect}">Example <b>Model</b></a></h2><a class="result__snippet">A <b>matching</b> post &amp; context.</a></div>'
        fetcher=Responses(html)
        result=ProviderRegistry(fetcher=fetcher).search('duckduckgo','"Example Model"')
        self.assertEqual(result['status'],'completed',result)
        self.assertEqual(result['results'],[{'url':'https://example.com/post?id=22#comment-9','title':'Example Model','snippet':'A matching post & context.'}])
        self.assertTrue(fetcher.calls[0][1]['honor_robots'])
        self.assertEqual(fetcher.calls[0][1]['delay'],3)
        policy=fetcher.calls[0][1]['url_policy']
        self.assertFalse(policy('https://unrelated.example/'))

    def test_duck_empty_marker_challenge_and_changed_shape_are_distinct(self):
        result=ProviderRegistry(fetcher=Responses('<div class="no-results__message">No results</div>')).search('duckduckgo','sample')
        self.assertEqual((result['status'],result['results']),('completed',[]))
        for body in ('<form id="challenge-form"></form>', '<script src="/anomaly.js"></script>','<html>Sign in or try later</html>'):
            with self.subTest(body=body):
                result=ProviderRegistry(fetcher=Responses(body)).search('duckduckgo','sample')
                self.assertEqual(result['status'],'error')
                self.assertTrue(result['error'])

    def test_robots_or_rate_limit_is_visible_without_retry_or_fallback(self):
        for failure in (RobotsDenied('Blocked by robots.txt'), FetchError('HTTP 429',status=429,retryable=True,retry_after=60)):
            fetcher=Responses(failure)
            result=ProviderRegistry(fetcher=fetcher).search('duckduckgo','sample')
            self.assertEqual(result['status'],'error')
            self.assertEqual(len(fetcher.calls),1)
            if failure.status==429:
                self.assertTrue(result['retryable'])
                self.assertEqual(result['retry_after'],60)

    def test_secret_redaction_in_errors_results_and_unexpected_exceptions(self):
        key='private+secret/token'
        message='bad key '+key+' encoded='+urlencode({'api_key':key})
        for payload in ({'error':message},FetchError(message),RuntimeError(message)):
            result=ProviderRegistry({'serpapi_key':key},Responses(payload)).search('google','sample')
            self.assertEqual(result['status'],'error')
            self.assertNotIn(key,json.dumps(result))
            self.assertNotIn('private%2Bsecret',json.dumps(result))
        payload={'organic_results':[{'link':'https://example.com/a','title':key,'snippet':key}]}
        result=ProviderRegistry({'serpapi_key':key},Responses(payload)).search('google','sample')
        self.assertNotIn(key,json.dumps(result))

    def test_result_deduplication_and_limits_preserve_distinct_posts(self):
        rows=[{'link':'https://example.com/post?id=1&utm_source=a'}, {'link':'https://example.com/post?id=1&utm_source=b'}, {'link':'https://example.com/post?id=2'}, {'link':'https://example.com/post?id=3'}]
        result=ProviderRegistry({'serpapi_key':'secret'},Responses({'organic_results':rows})).search('google','sample',limit=2)
        self.assertEqual([r['url'] for r in result['results']],['https://example.com/post?id=1','https://example.com/post?id=2'])

    def test_result_url_normalization_preserves_ids_query_order_and_fragment_routes(self):
        self.assertEqual(normalize_result_url('HTTPS://EXAMPLE.COM:443/post?id=7&id=8&utm_source=x&ref=author&fbclid=z#/post/9'),
                         'https://example.com/post?id=7&id=8&ref=author#/post/9')
        self.assertEqual(normalize_result_url('https://xn--bcher-kva.example/read?v=a%2Fb'), 'https://xn--bcher-kva.example/read?v=a%2Fb')
        for url in ('javascript:alert(1)','file:///etc/passwd','https://user:pass@example.com/', 'http://localhost/', 'http://10.0.0.1/', 'http://127.0.0.1/', 'http://2130706433/', 'http://0177.0.0.1/', 'http://computer.lan/', 'http://router.home.arpa/', 'https://example.com:22/', 'https://example.com/\r\nInjected'):
            with self.subTest(url=url),self.assertRaises(ValueError):
                normalize_result_url(url)

    def test_query_limits_unknown_engine_and_manual_urls(self):
        registry=ProviderRegistry({'serpapi_key':'secret'},Responses())
        for engine, query, limit in [('unknown','sample',10),('google','',10),('google','a\nb',10),('google','sample',True),('google','sample',21)]:
            with self.subTest(engine=engine,query=query,limit=limit),self.assertRaises(ValueError):
                registry.search(engine,query,limit)
        result=registry.search('yandex','x'*401)
        self.assertEqual(result['status'],'error')
        self.assertIn('400',result['error'])
        for engine in ENGINE_IDS:
            url=manual_search_url(engine,'"A & B"')
            self.assertEqual(urlsplit(url).scheme,'https')
            self.assertIn('"A & B"', [value for values in parse_qs(urlsplit(url).query).values() for value in values])


if __name__=='__main__':
    unittest.main()
