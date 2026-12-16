import { portfolio } from '../../lib/data';

// Last deployed portfolio data; GitHub Actions falls back to it when the price service is down.
export const GET = () =>
  new Response(JSON.stringify(portfolio), { headers: { 'Content-Type': 'application/json; charset=utf-8' } });
