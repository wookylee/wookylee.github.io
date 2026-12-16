import { market } from '../../lib/data';

// Last deployed market data; GitHub Actions falls back to it when the price service is down.
export const GET = () =>
  new Response(JSON.stringify(market), { headers: { 'Content-Type': 'application/json; charset=utf-8' } });
