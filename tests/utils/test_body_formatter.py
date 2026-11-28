from unittest import TestCase

from parameterized import parameterized

from ddfastapi.utils.body_formatter import DEFAULT_MAX_BODY_LOG_SIZE, format_body


class TestFormatBody(TestCase):
    @parameterized.expand(
        [
            ('object', b'{"a": 1}', {'a': 1}),
            ('list', b'[1, 2]', {'items': [1, 2]}),
            ('string', b'"ok"', {'raw': 'ok'}),
            ('number', b'42', {'raw': 42}),
            ('null', b'null', {'raw': None}),
        ]
    )
    def test_json_body_is_an_object(self, _name, body, expected):
        # Act & Assert
        self.assertEqual(format_body(body, 'application/json'), expected)

    @parameterized.expand(
        [
            ('with_charset', 'application/json; charset=utf-8'),
            ('upper_case', 'Application/JSON'),
            ('suffix', 'application/problem+json'),
        ]
    )
    def test_json_media_types(self, _name, content_type):
        # Act & Assert
        self.assertEqual(format_body(b'{"a": 1}', content_type), {'a': 1})

    @parameterized.expand(
        [
            ('text', b'hello', 'text/plain; charset=utf-8', {'content_type': 'text/plain', 'size': 5}),
            ('binary', b'\x89PNG', 'image/png', {'content_type': 'image/png', 'size': 4}),
            ('no_content_type', b'{"a": 1}', None, {'content_type': None, 'size': 8}),
            ('broken_json', b'{"a": ', 'application/json', {'content_type': 'application/json', 'size': 6}),
            ('not_utf8', b'\xff\xfe', 'application/json', {'content_type': 'application/json', 'size': 2}),
        ]
    )
    def test_anything_else_is_its_content_type_and_size(self, _name, body, content_type, expected):
        # Act & Assert
        self.assertEqual(format_body(body, content_type), expected)

    def test_body_over_the_limit_is_not_parsed(self):
        # Arrange
        body = b'{"a": "' + b'x' * 20 + b'"}'

        # Act & Assert
        self.assertEqual(
            format_body(body, 'application/json', max_size=len(body) - 1),
            {'content_type': 'application/json', 'size': len(body)},
        )
        self.assertEqual(format_body(body, 'application/json', max_size=len(body)), {'a': 'x' * 20})

    def test_size_of_a_body_that_was_not_kept(self):
        # Act & Assert
        self.assertEqual(
            format_body(b'', 'application/json', max_size=10, size=5000), {'content_type': 'application/json', 'size': 5000}
        )

    def test_default_limit_is_one_megabyte(self):
        # Act & Assert
        self.assertEqual(DEFAULT_MAX_BODY_LOG_SIZE, 1024 * 1024)
