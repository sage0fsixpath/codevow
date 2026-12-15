"""Adapter shared by all benchmark scenarios; adapter_config.scenario selects the decoder."""
from codevow_bench_sdk import decode


class Adapter:
    def initialize(self, config):
        self.scenario = config["scenario"]

    def decode_response(self, response):
        return decode(self.scenario, response["body"])

    def normalize_result(self, result):
        return result

    def extract_observations(self, result):
        return {k: {"value": v, "type": type(v).__name__} for k, v in sorted(result.items())}
