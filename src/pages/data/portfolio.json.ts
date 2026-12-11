import { portfolio } from '../../lib/data';

// 마지막으로 배포된 계산 결과. 시세 수집이 실패한 날 GitHub Actions가 이 값을 대신 쓴다.
export const GET = () =>
  new Response(JSON.stringify(portfolio), { headers: { 'Content-Type': 'application/json; charset=utf-8' } });
