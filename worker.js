// Cloudflare Worker. Secrets: GITHUB_TOKEN, SEARCH_KEY. Variables: REPO (owner/name), ORIGIN (https://you.github.io)
export default {
  async fetch(req, env) {
    const headers = {'Access-Control-Allow-Origin': env.ORIGIN, 'Access-Control-Allow-Headers': 'x-search-key'};
    if (req.method === 'OPTIONS') return new Response(null, {headers});
    if (req.method !== 'POST' || !env.SEARCH_KEY || req.headers.get('x-search-key') !== env.SEARCH_KEY)
      return new Response('Forbidden', {status: 403, headers});
    const r = await fetch(`https://api.github.com/repos/${env.REPO}/actions/workflows/discover.yml/dispatches`, {
      method: 'POST',
      headers: {Authorization: `Bearer ${env.GITHUB_TOKEN}`, Accept: 'application/vnd.github+json', 'User-Agent': 'jackpot-search'},
      body: JSON.stringify({ref: 'main'})
    });
    return new Response(null, {status: r.ok ? 202 : 502, headers});
  }
};
