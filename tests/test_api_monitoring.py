"""Reputation-monitoring API integration without sending identifiers off-host."""

import json
import unittest

import test_api


class FixtureSearch:
    def __init__(self):
        self.calls = []

    def catalog(self):
        return [{'id': engine, 'name': engine.title(), 'provider': 'fixture', 'mode': 'test',
                 'available': engine in ('google', 'duckduckgo'), 'reason': '' if engine in ('google', 'duckduckgo') else 'Fixture unavailable'}
                for engine in ('google', 'bing', 'yahoo', 'yandex', 'baidu', 'naver', 'duckduckgo', 'brave')]

    def search(self, engine, query, limit=10):
        self.calls.append((engine, query, limit))
        if engine not in ('google', 'duckduckgo'):
            return {'engine': engine, 'status': 'unavailable', 'results': [], 'error': 'Fixture unavailable', 'retryable': False}
        return {'engine': engine, 'provider': 'fixture', 'mode': 'test', 'status': 'completed',
                'results': [{'url': 'https://example.com/posts/123?utm_source=' + engine,
                             'title': 'Example Model post', 'snippet': 'Example Alias @model.work is mentioned here.'}],
                'error': '', 'retryable': False}


class MonitoringAPITests(unittest.TestCase):
    setUp = test_api.HTTPTests.setUp
    tearDown = test_api.HTTPTests.tearDown
    request = test_api.HTTPTests.request
    login = test_api.HTTPTests.login
    create_model = test_api.HTTPTests.create_model

    def model(self):
        return self.create_model(name='Example Model', aliases=['Example Alias'],
                                 phone_numbers=['+1 555 010 1234'], email_addresses=['model@example.com'],
                                 social_accounts=[{'platform': 'Instagram', 'username': '@model.main'},
                                                  {'platform': 'Instagram', 'username': '@model.work'}])

    def complete(self, run_id):
        for _ in range(100):
            run = self.app.monitoring.run(run_id)
            if run['status'] not in ('queued', 'running'):
                return run
            self.app.monitoring.process_once()
        self.fail('Fixture run did not complete')

    def test_model_schedule_defaults_and_identifier_preview(self):
        self.login()
        model = self.model()
        status, data, _ = self.request('GET', f"/api/models/{model['id']}/monitoring")
        self.assertEqual(status, 200, data)
        self.assertFalse(data['profile']['enabled'])
        self.assertEqual(data['profile']['interval_hours'], 24)
        queries = json.dumps(data['query_preview'], ensure_ascii=False)
        for value in ('Example Model', 'Example Alias', '555', 'model.main', 'model.work'):
            self.assertIn(value, queries)
        self.assertNotIn('model@example.com', queries)
        status, saved, _ = self.request('PATCH', f"/api/models/{model['id']}/monitoring",
                                        {'enabled': True, 'interval_hours': 12, 'engines': ['duckduckgo'], 'include_emails': True})
        self.assertEqual(status, 200, saved)
        self.assertTrue(saved['profile']['enabled'])
        self.assertEqual(saved['profile']['interval_hours'], 12)
        self.assertIn('model@example.com', json.dumps(saved['query_preview']))
        overview = self.request('GET', '/api/monitoring')[1]
        self.assertIn(model['id'], [p['model_id'] for p in overview['profiles']])

    def test_provider_credentials_masked_preserved_cleared_and_never_exported(self):
        self.login()
        secret = 'fixture-serpapi-key-not-a-real-secret'
        status, saved, _ = self.request('PATCH', '/api/monitoring/providers', {'serpapi_key': secret, 'brave_key': 'fixture-brave-key'})
        self.assertEqual(status, 200, saved)
        self.assertTrue(saved['serpapi_configured'])
        self.assertTrue(saved['brave_configured'])
        self.assertNotIn(secret, json.dumps(saved))
        self.request('PATCH', '/api/monitoring/providers', {'serpapi_key': ''})
        self.assertEqual(self.store.setting('monitor_provider_keys')['serpapi_key'], secret)
        for path in ('/api/monitoring/providers', '/api/monitoring', '/api/settings', '/api/export/catalog', '/api/logs'):
            self.assertNotIn(secret, json.dumps(self.request('GET', path)[1]), path)
        self.request('PATCH', '/api/monitoring/providers', {'clear_serpapi': True})
        status, cleared, _ = self.request('GET', '/api/monitoring/providers')
        self.assertEqual(status, 200)
        self.assertFalse(cleared['serpapi_configured'])
        self.assertTrue(cleared['brave_configured'])

    def test_run_coverage_dedup_review_draft_and_rescan_preserve_decision(self):
        self.login()
        model = self.model()
        self.app.monitoring.registry = FixtureSearch()
        self.request('PATCH', f"/api/models/{model['id']}/monitoring", {'engines': ['google', 'duckduckgo', 'bing']})
        status, queued, _ = self.request('POST', f"/api/models/{model['id']}/monitoring/run", {})
        self.assertEqual(status, 202, queued)
        run = self.complete(queued['run']['id'])
        self.assertEqual(run['status'], 'partial', run)
        self.assertEqual(len(run['coverage']), 3)
        response = self.request('GET', f"/api/monitoring/findings?model_id={model['id']}")[1]
        self.assertEqual(response['total'], 1, response)
        finding = response['findings'][0]
        self.assertEqual(finding['status'], 'new')
        self.assertEqual(set(finding['engines']), {'google', 'duckduckgo'})
        draft_path = f"/api/monitoring/findings/{finding['id']}/draft"
        self.assertEqual(self.request('GET', draft_path)[0], 400)
        status, reviewed, _ = self.request('POST', '/api/monitoring/findings/review',
                                          {'ids': [finding['id']], 'status': 'approved_for_removal',
                                           'removal_reason': 'This post contains information I want reviewed for removal.', 'notes': 'Owner reviewed'})
        self.assertEqual(status, 200, reviewed)
        status, draft, _ = self.request('GET', draft_path)
        self.assertEqual(status, 200, draft)
        self.assertIn('https://example.com/posts/123', draft['body'])
        self.assertIn('This post contains', draft['body'])
        self.assertNotIn('model@example.com', draft['body'])
        self.assertIn('help_links', draft)
        later = self.request('POST', f"/api/models/{model['id']}/monitoring/run", {})[1]['run']
        self.complete(later['id'])
        current = self.request('GET', f"/api/monitoring/findings/{finding['id']}")[1]['finding']
        self.assertEqual(current['status'], 'approved_for_removal')
        self.assertEqual(current['notes'], 'Owner reviewed')

    def test_manual_finding_is_reviewable_without_search_credentials(self):
        self.login()
        model = self.model()
        route = f"/api/models/{model['id']}/monitoring/findings"
        status, data, _ = self.request('POST', route, {'url': 'https://example.com/manual', 'title': 'Review this post', 'notes': 'Found manually'})
        self.assertEqual(status, 201, data)
        finding = data['finding']
        self.assertEqual(finding['model_id'], model['id'])
        self.assertEqual(finding['status'], 'new')
        self.assertEqual(self.request('POST', route, {'url': 'http://127.0.0.1/private'})[0], 400)
        self.assertEqual(self.request('POST', route, {'url': 'javascript:alert(1)'})[0], 400)
        self.request('POST', '/api/monitoring/findings/review', {'ids': [finding['id']], 'status': 'irrelevant'})
        self.assertEqual(self.request('GET', '/api/monitoring/findings?status=irrelevant')[1]['total'], 1)

    def test_auth_csrf_validation_and_cross_model_review_scope(self):
        self.assertEqual(self.request('GET', '/api/monitoring', authenticated=False)[0], 401)
        self.login()
        model = self.model()
        route = f"/api/models/{model['id']}/monitoring"
        self.assertEqual(self.request('PATCH', route, {'enabled': True}, csrf=False)[0], 403)
        self.assertEqual(self.request('PATCH', route, {'interval_hours': 0})[0], 400)
        self.assertEqual(self.request('PATCH', route, {'engines': ['invented']})[0], 400)
        self.assertEqual(self.request('PATCH', '/api/monitoring/providers', {'brave_key': 'unsafe\r\nvalue'})[0], 400)
        self.assertEqual(self.request('PATCH', '/api/monitoring/providers', {'brave_key': 'unsupported-☃'})[0], 400)
        other = self.create_model(name='Unrelated model')
        finding = self.request('POST', f"/api/models/{other['id']}/monitoring/findings", {'url': 'https://example.com/other'})[1]['finding']
        status, _, _ = self.request('POST', '/api/monitoring/findings/review', {'ids': [finding['id']], 'model_id': model['id'], 'status': 'irrelevant'})
        self.assertEqual(status, 400)
        self.assertEqual(self.request('GET', f"/api/monitoring/findings/{finding['id']}")[1]['finding']['status'], 'new')


if __name__ == '__main__':
    unittest.main()
