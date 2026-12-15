// Codevow adapter for example-payment-sdk-js. Runs inside each SDK environment.
// The SDK module is passed in by Codevow (so the same adapter works against every installed version).

export class PrecisionLoss extends Error {}

export class Adapter {
  async initialize(config, sdk) {
    this.config = config;
    this.sdk = sdk;
  }

  async decodeResponse(response) {
    // The mock transport returns the exact response text, so the SDK parses it like a real HTTP body.
    const transport = async () => ({ status: response.status, headers: response.headers, body: response.raw_body });
    const client = new this.sdk.PaymentsClient({ apiKey: "sk_test_codevow_placeholder", transport });
    const payment = await client.payments.retrieve("pay_1");
    // Expectation: a numeric id must keep every digit (JavaScript numbers lose precision above 2^53).
    const sent = response.raw_body.match(/"payment_id":\s*(-?\d+)\b/);
    if (sent && String(payment.payment_id) !== sent[1]) {
      throw new PrecisionLoss(`payment_id ${sent[1]} decoded as ${payment.payment_id}`);
    }
    return payment;
  }

  async normalizeResult(result) {
    return result;
  }

  async extractObservations(result) {
    return Object.fromEntries(Object.keys(result).sort().map((k) => [k, { value: result[k], type: typeof result[k] }]));
  }

  failureSignature(err) {
    if (err instanceof PrecisionLoss) return "PrecisionLoss[payment_id]";
    if (Array.isArray(err?.issues)) {  // ZodError
      const parts = err.issues.map((i) => `${i.path.join(".")}:${i.code}`).sort();
      return `${err.constructor.name}[${parts.join(";")}]`;
    }
    return null;
  }
}
