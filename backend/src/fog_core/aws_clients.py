from __future__ import annotations

from typing import Any

try:
    import boto3
    from botocore.exceptions import ClientError
    from boto3.dynamodb.conditions import Key as DdbKey
except ImportError:
    boto3 = None  # type: ignore[assignment]

    class ClientError(Exception):  # type: ignore[no-redef]
        def __init__(self, error_response: dict[str, Any], operation_name: str = "") -> None:
            self.response = error_response
            self.operation_name = operation_name
            super().__init__(str(error_response))

    class _CondExpr:
        def __init__(self, values: tuple[Any, ...]) -> None:
            self._values = values

        def __and__(self, other: "_CondExpr") -> "_CondExpr":
            return _CondExpr(self._values + other._values)

    class DdbKey:  # type: ignore[no-redef]
        def __init__(self, name: str) -> None:
            self.name = name

        def eq(self, value: Any) -> _CondExpr:
            return _CondExpr((self, value))

        def begins_with(self, value: Any) -> _CondExpr:
            return _CondExpr((self, value))


def get_boto_client(service_name: str) -> Any:
    if boto3 is None:
        return None
    return boto3.client(service_name)


def get_ddb_resource() -> Any:
    if boto3 is None:
        return None
    return boto3.resource("dynamodb")
