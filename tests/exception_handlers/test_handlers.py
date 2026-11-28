from unittest import IsolatedAsyncioTestCase

from dddesign.structure.domains.errors import BaseError, CollectionError
from fastapi import FastAPI, HTTPException
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, Field
from starlette.exceptions import HTTPException as StarletteHTTPException

from ddfastapi.exception_handlers import (
    handle_base_error,
    handle_collection_error,
    handle_http_exception,
    handle_request_validation_error,
)
from tests.asgi import call


class ProfileNotFoundError(BaseError):
    message = 'Profile {profile_id} is not found'
    status_code = 404


class EmailTakenError(BaseError):
    message = 'Email is taken'
    status_code = 409
    field_name = 'email'


class Price(BaseModel):
    amount: int
    currency: str = Field(pattern=r'^\p{Lu}{3}$')


class Order(BaseModel):
    name: str
    prices: list[Price]


def build_app() -> FastAPI:
    app = FastAPI()
    app.add_exception_handler(BaseError, handle_base_error)  # type: ignore[arg-type]
    app.add_exception_handler(CollectionError, handle_collection_error)  # type: ignore[arg-type]
    app.add_exception_handler(StarletteHTTPException, handle_http_exception)  # type: ignore[arg-type]
    app.add_exception_handler(RequestValidationError, handle_request_validation_error)  # type: ignore[arg-type]

    @app.get('/base-error')
    async def base_error() -> None:
        raise ProfileNotFoundError(profile_id=7)

    @app.get('/collection-error')
    async def collection_error(single: bool = False) -> None:
        errors = CollectionError()
        errors.add(EmailTakenError())
        if not single:
            errors.add(ProfileNotFoundError(profile_id=7))
        raise errors

    @app.get('/http-exception')
    async def http_exception() -> None:
        raise HTTPException(status_code=403, detail='User {user_id} is not allowed')

    @app.get('/http-exception/structured')
    async def http_exception_structured() -> None:
        raise HTTPException(status_code=409, detail={'reason': 'busy', 'retry_in': 5})

    @app.get('/http-exception/default')
    async def http_exception_default() -> None:
        raise HTTPException(status_code=401)

    @app.post('/orders/{order_id}')
    async def create_order(order_id: int, order: Order, limit: int = 10) -> Order:  # noqa: ARG001
        return order

    return app


def error(message: str, error_code: str = 'base_error', status_code: int = 400, field_name: str | None = None) -> dict:
    return {'message': message, 'error_code': error_code, 'status_code': status_code, 'field_name': field_name}


class TestExceptionHandlers(IsolatedAsyncioTestCase):
    def setUp(self):
        self.app = build_app()

    async def test_base_error(self):
        # Act
        response = await call(self.app, 'GET', '/base-error')

        # Assert
        self.assertEqual(response.status_code, 404)
        self.assertEqual(
            response.json(), {'errors': [error('Profile 7 is not found', 'profile_not_found_error', status_code=404)]}
        )

    async def test_collection_error_of_several_is_a_400(self):
        # Act
        response = await call(self.app, 'GET', '/collection-error')

        # Assert
        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.json(),
            {
                'errors': [
                    error('Email is taken', 'email_taken_error', status_code=409, field_name='email'),
                    error('Profile 7 is not found', 'profile_not_found_error', status_code=404),
                ]
            },
        )

    async def test_collection_error_of_one_takes_its_status(self):
        # Act
        response = await call(self.app, 'GET', '/collection-error?single=true')

        # Assert
        self.assertEqual(response.status_code, 409)
        self.assertEqual(
            response.json(), {'errors': [error('Email is taken', 'email_taken_error', status_code=409, field_name='email')]}
        )

    async def test_http_exception_detail_is_taken_literally(self):
        # Act
        response = await call(self.app, 'GET', '/http-exception')

        # Assert: the braces are text, not a placeholder of the error message
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json(), {'errors': [error('User {user_id} is not allowed', status_code=403)]})

    async def test_http_exception_detail_that_is_not_a_string_is_dumped(self):
        # Act
        response = await call(self.app, 'GET', '/http-exception/structured')

        # Assert
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json(), {'errors': [error('{"reason": "busy", "retry_in": 5}', status_code=409)]})

    async def test_http_exception_without_detail_says_the_status(self):
        # Act
        response = await call(self.app, 'GET', '/http-exception/default')

        # Assert
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json(), {'errors': [error('Unauthorized', status_code=401)]})

    async def test_router_errors_are_answered_when_registered_for_the_starlette_class(self):
        # Act
        not_found = await call(self.app, 'GET', '/nowhere')
        not_allowed = await call(self.app, 'DELETE', '/base-error')

        # Assert
        self.assertEqual((not_found.status_code, not_found.json()), (404, {'errors': [error('Not Found', status_code=404)]}))
        self.assertEqual(
            (not_allowed.status_code, not_allowed.json()),
            (405, {'errors': [error('Method Not Allowed', status_code=405)]}),
        )

    async def test_request_validation_error_lists_every_field(self):
        # Act
        response = await call(
            self.app,
            'POST',
            '/orders/first?limit=many',
            json_body={'prices': [{'amount': 1, 'currency': 'EUR'}, {'amount': 'x', 'currency': 'eur'}]},
        )

        # Assert: the source of a field (path, query, body) is not part of its name
        self.assertEqual(response.status_code, 400)
        fields = {item['field_name']: item for item in response.json()['errors']}
        self.assertEqual(set(fields), {'order_id', 'limit', 'name', 'prices.1.amount', 'prices.1.currency'})
        self.assertEqual(fields['name'], error('Field required', field_name='name'))
        self.assertEqual({item['status_code'] for item in fields.values()}, {400})

    async def test_validation_message_is_taken_literally(self):
        # Act
        response = await call(
            self.app, 'POST', '/orders/1', json_body={'name': 'a', 'prices': [{'amount': 1, 'currency': 'eur'}]}
        )

        # Assert: the pattern holds braces
        self.assertEqual(
            response.json(),
            {'errors': [error("String should match pattern '^\\p{Lu}{3}$'", field_name='prices.0.currency')]},
        )

    async def test_valid_request_is_left_alone(self):
        # Arrange
        order = {'name': 'a', 'prices': [{'amount': 1, 'currency': 'EUR'}]}

        # Act
        response = await call(self.app, 'POST', '/orders/1', json_body=order)

        # Assert
        self.assertEqual((response.status_code, response.json()), (200, order))
