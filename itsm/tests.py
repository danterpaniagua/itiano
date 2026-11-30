from django.test import SimpleTestCase

from .templatetags.itsm_filters import render_description


class RenderDescriptionTests(SimpleTestCase):
    def test_plain_text_is_escaped_and_keeps_line_breaks(self):
        out = render_description('x < y & z\nnext')
        self.assertIn('&lt;', out)
        self.assertIn('&amp;', out)
        self.assertIn('<br>', out)

    def test_script_tag_is_removed(self):
        out = render_description('<p>hello</p><script>alert(1)</script>')
        self.assertIn('<p>hello</p>', out)
        self.assertNotIn('<script', out)
        self.assertNotIn('alert(1)', out)

    def test_event_handler_attribute_is_removed(self):
        out = render_description('<img src="https://x.test/a.png" onerror="alert(1)">')
        self.assertIn('src="https://x.test/a.png"', out)
        self.assertNotIn('onerror', out)

    def test_javascript_url_is_removed(self):
        out = render_description('<a href="javascript:alert(1)">x</a>')
        self.assertNotIn('javascript:', out)

    def test_safe_html_and_links_are_kept(self):
        out = render_description('<p><strong>Bold</strong> <a href="https://x.test">link</a></p><ul><li>one</li></ul>')
        self.assertIn('<strong>Bold</strong>', out)
        self.assertIn('href="https://x.test"', out)
        self.assertIn('noopener', out)
        self.assertIn('<li>one</li>', out)

    def test_empty_value(self):
        self.assertEqual(render_description(''), '')
        self.assertEqual(render_description(None), '')
