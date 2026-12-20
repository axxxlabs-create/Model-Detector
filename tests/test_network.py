import socket
import unittest
from unittest.mock import patch

from imagedetector.net import BlockedURL, FetchError, RobotsDenied, SafeFetcher, normalize_url, public_addresses


class NetworkTests(unittest.TestCase):
    def resolver(self, addresses):
        return lambda *args, **kwargs: [(socket.AF_INET6 if ":" in ip else socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, 443)) for ip in addresses]

    def test_rejects_local_private_reserved_and_mixed_resolution(self):
        for addresses in (["127.0.0.1"], ["10.0.0.1"], ["169.254.169.254"], ["::1"],
                          ["8.8.8.8", "192.168.1.3"], ["0.0.0.0"], ["224.0.0.1"], ["64:ff9b::7f00:1"]):
            with self.subTest(addresses=addresses), self.assertRaises(BlockedURL):
                public_addresses("https://images.test/a", self.resolver(addresses))
        url, addresses = public_addresses("https://example.com/a", self.resolver(["8.8.8.8"]))
        self.assertEqual(addresses[0][-1][0], "8.8.8.8")

    def test_bad_schemes_credentials_and_ports(self):
        for url in ["file:///etc/passwd", "http://user:pass@example.com/a", "http://example.com:22/", "https://example.com/\r\nHost: local", "http://example.com\\@localhost/"]:
            with self.subTest(url=url), self.assertRaises(BlockedURL):
                normalize_url(url)
        self.assertEqual(normalize_url("HTTPS://EXAMPLE.COM:443/a#x"), "https://example.com/a")

    def test_redirect_is_revalidated_before_connecting(self):
        class Response:
            status = 302
            def getheaders(self):
                return [("location", "https://127.0.0.1/private")]
        class Connection:
            calls = []
            def __init__(self, host, *args, **kwargs):
                self.calls.append(host)
            def request(self, *args, **kwargs):
                pass
            def getresponse(self):
                return Response()
            def close(self):
                pass
        def validation(url):
            if "127.0.0.1" in url:
                raise BlockedURL("private")
            return url, [(socket.AF_INET, socket.SOCK_STREAM, 6, ("8.8.8.8", 443))]
        with patch("imagedetector.net.public_addresses", validation), patch("imagedetector.net._PinnedHTTPConnection", Connection):
            with self.assertRaises(BlockedURL):
                SafeFetcher().fetch("https://example.com/", honor_robots=False)
        self.assertEqual(Connection.calls, ["example.com"])


    def test_robots_denial_prevents_content_request(self):
        class Response:
            status = 200
            remaining = b"User-agent: *\nDisallow: /private\n"
            def getheaders(self):
                return [("content-type", "text/plain")]
            def read(self, count):
                result, self.remaining = self.remaining[:count], self.remaining[count:]
                return result
        class Connection:
            requests = []
            def __init__(self, *args, **kwargs):
                pass
            def request(self, method, path, **kwargs):
                self.requests.append(path)
            def getresponse(self):
                return Response()
            def close(self):
                pass
        def validation(url):
            return url, [(socket.AF_INET, socket.SOCK_STREAM, 6, ("8.8.8.8", 443))]
        with patch("imagedetector.net.public_addresses", validation), patch("imagedetector.net._PinnedHTTPConnection", Connection):
            with self.assertRaises(RobotsDenied):
                SafeFetcher().fetch("https://example.com/private/image.png")
        self.assertEqual(Connection.requests, ["/robots.txt"])

    def test_declared_response_size_is_rejected_before_body_read(self):
        class Response:
            status = 200
            def getheaders(self):
                return [("content-length", "99999")]
            def read(self, count):
                raise AssertionError("Oversized response body should never be read")
        class Connection:
            def __init__(self, *args, **kwargs):
                pass
            def request(self, *args, **kwargs):
                pass
            def getresponse(self):
                return Response()
            def close(self):
                pass
        def validation(url):
            return url, [(socket.AF_INET, socket.SOCK_STREAM, 6, ("8.8.8.8", 443))]
        with patch("imagedetector.net.public_addresses", validation), patch("imagedetector.net._PinnedHTTPConnection", Connection):
            with self.assertRaisesRegex(FetchError, "size limit"):
                SafeFetcher().fetch("https://example.com/large", max_bytes=100, honor_robots=False)

    def test_api_token_only_allowed_for_https_without_redirects(self):
        class Response:
            status = 200
            def getheaders(self):
                return [("content-length", "0")]
            def read(self, count):
                return b""
        class Connection:
            requests = []
            def __init__(self, *args, **kwargs):
                pass
            def request(self, method, path, **kwargs):
                self.requests.append(kwargs['headers'])
            def getresponse(self):
                return Response()
            def close(self):
                pass
        def validation(url):
            return url, [(socket.AF_INET, socket.SOCK_STREAM, 6, ("8.8.8.8", 443))]
        with patch("imagedetector.net.public_addresses", validation), patch("imagedetector.net._PinnedHTTPConnection", Connection):
            for url, redirects in (("https://api.search.brave.com/",0),("https://api.search.brave.com/",2),("http://api.search.brave.com/",0)):
                SafeFetcher().fetch(url, honor_robots=False, max_redirects=redirects,
                                    headers={"X-Subscription-Token":"private-api-key"})
        self.assertEqual(Connection.requests[0].get('X-Subscription-Token'),'private-api-key')
        self.assertNotIn('X-Subscription-Token',Connection.requests[1])
        self.assertNotIn('X-Subscription-Token',Connection.requests[2])

    def test_api_token_never_follows_redirect(self):
        class Response:
            status = 302
            def getheaders(self):
                return [("location", "https://other.example/token-capture")]
        class Connection:
            calls = []
            def __init__(self, host, *args, **kwargs):
                self.calls.append(host)
            def request(self, *args, **kwargs):
                pass
            def getresponse(self):
                return Response()
            def close(self):
                pass
        def validation(url):
            return url, [(socket.AF_INET, socket.SOCK_STREAM, 6, ("8.8.8.8", 443))]
        with patch("imagedetector.net.public_addresses", validation), patch("imagedetector.net._PinnedHTTPConnection", Connection):
            with self.assertRaisesRegex(FetchError,'redirects'):
                SafeFetcher().fetch('https://api.search.brave.com/', honor_robots=False, max_redirects=0,
                                    headers={'X-Subscription-Token':'private-api-key'})
        self.assertEqual(Connection.calls,['api.search.brave.com'])


if __name__ == "__main__":
    unittest.main()
