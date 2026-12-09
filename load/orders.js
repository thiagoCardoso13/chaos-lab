// Constant arrival rate: the load does not slow down when the system does, as real clients would not.
// Every order has a unique customer address that starts with RUN_ID, so the runner can find
// exactly the orders of one experiment in the databases afterwards.
import http from 'k6/http';

export const options = {
  scenarios: {
    orders: {
      executor: 'constant-arrival-rate',
      rate: Number(__ENV.RATE || 20),
      timeUnit: '1s',
      duration: `${__ENV.DURATION || 60}s`,
      preAllocatedVUs: 40,
      maxVUs: 400,
    },
  },
};

export default function () {
  // One order in ten is above the 1000 EUR payment limit, so it must end CANCELLED.
  const overLimit = __ITER % 10 === 0;
  const body = JSON.stringify({
    customerEmail: `${__ENV.RUN_ID}.${__VU}.${__ITER}@chaos.test`,
    items: [{ product: 'Keyboard', quantity: 1, unitPrice: overLimit ? 1200.0 : 24.95 }],
  });
  http.post(`${__ENV.BASE_URL}/orders`, body, {
    headers: { 'Content-Type': 'application/json' },
    timeout: '10s',
  });
}
