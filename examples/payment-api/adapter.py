"""Codevow adapter for example-payment-sdk.

Runs inside each SDK environment (never inside the Codevow engine). It tells Codevow how to push a
mock HTTP response through the SDK's real decoding path and what to observe afterwards.
"""
import json

from example_payment_sdk import PaymentsClient


class Adapter:
    def initialize(self, config):
        self.config = config

    def decode_response(self, response):
        def mock_transport(method, url, headers, body=None):
            return response["status"], response["headers"], json.dumps(response["body"]).encode()

        # Fresh client per call: no state carried between cases.
        client = PaymentsClient(api_key="sk_test_codevow_placeholder", transport=mock_transport)
        return client.payments.retrieve("pay_1")

    def normalize_result(self, result):
        return result.model_dump(mode="python")

    def extract_observations(self, result):
        return {k: {"value": v, "type": type(v).__name__} for k, v in sorted(result.items())}

    def failure_signature(self, exc):
        errors = getattr(exc, "errors", None)
        if callable(errors):  # pydantic.ValidationError
            parts = sorted(".".join(map(str, e["loc"])) + ":" + e["type"] for e in errors())
            return f"{type(exc).__name__}[{';'.join(parts)}]"
        return None  # fall back to Codevow's default signature
