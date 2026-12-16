"""Codevow adapter for qdrant-client: the real QdrantClient, over an httpx mock transport.

`get_collection` runs the client's own HTTP layer and generated pydantic models. Observations are the
values decoded from what the server sent (exclude_unset), so newer models with more optional
fields do not register as differences.
"""
import httpx
from qdrant_client import QdrantClient


class Adapter:
    def initialize(self, config):
        self.config = config

    def decode_response(self, response):
        def handler(request):
            if request.url.path == "/collections/demo":
                return httpx.Response(response["status"], content=response["raw_body"].encode(),
                                      headers={"content-type": "application/json"})
            return httpx.Response(200, json={"title": "qdrant", "version": "mock"})  # version probes

        kwargs = {"url": "http://qdrant.invalid:6333", "transport": httpx.MockTransport(handler)}
        try:
            client = QdrantClient(**kwargs, check_compatibility=False)
        except TypeError:  # older clients have no compatibility check
            client = QdrantClient(**kwargs)
        return client.get_collection("demo")

    def normalize_result(self, result):
        return result.model_dump(mode="json", exclude_unset=True)

    def extract_observations(self, result):
        return {k: result[k] for k in sorted(result)}
    # No failure_signature: Codevow's default handles pydantic errors, including union branches.
