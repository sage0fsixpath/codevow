// example-payment-sdk-js 1.0.0 (synthetic), written against the baseline contract.
import { z } from "zod";

export const Payment = z.object({
  payment_id: z.string(),
  amount: z.number().int(),
  currency: z.string().default("usd"),
  status: z.enum(["success", "pending", "failed"]),
  description: z.string().nullable().optional(),
});

export class APIError extends Error {
  constructor(status, body) { super(`API returned ${status}`); this.status = status; this.body = body; }
}

async function fetchTransport(method, url, headers) {
  const r = await fetch(url, { method, headers });
  return { status: r.status, headers: Object.fromEntries(r.headers), body: await r.text() };
}

export class PaymentsClient {
  constructor({ apiKey, baseUrl = "https://api.example-payments.invalid/v1", transport = fetchTransport }) {
    this.apiKey = apiKey; this.baseUrl = baseUrl; this.transport = transport;
    this.payments = { retrieve: (id) => this.#retrieve(id) };
  }
  async #retrieve(id) {
    const res = await this.transport("GET", `${this.baseUrl}/payments/${id}`, { Authorization: `Bearer ${this.apiKey}` });
    const data = JSON.parse(res.body);
    if (res.status >= 400) throw new APIError(res.status, data);
    return Payment.parse(data);
  }
}
