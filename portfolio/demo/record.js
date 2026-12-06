// 데모 녹화: 일회용 인수 환경(web 8013, api 8012, DB tracker_accept)에서 시나리오와 업무 기능을 자막과 함께 녹화한다.
const { chromium } = require('../../tests/acceptance/node_modules/playwright');
const { execFileSync } = require('node:child_process');
const fs = require('fs');
const OUT = process.env.DEMO_OUT || require('path').join(__dirname, '../../tmp/demo-video/');
const WEB = 'http://127.0.0.1:8013';
const API = 'http://127.0.0.1:8012';
// 설치된 Playwright 브라우저 버전이 패키지와 다르면 DEMO_CHROME 으로 실행 파일을 지정한다
const EXE = process.env.DEMO_CHROME || undefined;
const log = (...a) => console.log(new Date().toISOString().slice(11, 19), ...a);

async function cap(page, title, sub) {
  await page.evaluate(([t, s]) => {
    let el = document.getElementById('demo-cap');
    if (!el) {
      el = document.createElement('div'); el.id = 'demo-cap';
      el.style.cssText = 'position:fixed;left:0;right:0;bottom:0;z-index:99999;background:rgba(20,30,90,.93);color:#fff;padding:10px 22px 12px;font-family:"Malgun Gothic",sans-serif;pointer-events:none';
      document.body.appendChild(el);
      document.body.style.paddingBottom = '70px';
    }
    el.innerHTML = '';
    const a = document.createElement('div'); a.style.cssText = 'font-size:19px;font-weight:700'; a.textContent = t; el.appendChild(a);
    if (s) { const b = document.createElement('div'); b.style.cssText = 'font-size:14.5px;margin-top:3px;opacity:.92'; b.textContent = s; el.appendChild(b); }
  }, [title, sub || '']);
}
const pause = (page, ms) => page.waitForTimeout(ms);

async function login(page, email, name) {
  await page.goto(WEB + '/login');
  await page.evaluate(() => { try { sessionStorage.clear(); } catch (e) {} });
  await page.goto(WEB + '/login');
  await page.getByRole('textbox', { name: '이메일' }).fill(email);
  await page.getByRole('button', { name: '로그인' }).click();
  await page.getByRole('heading', { name: '대시보드' }).waitFor();
}
async function ask(page, q, timeout = 150000) {
  const box = page.getByRole('textbox', { name: '코파일럿에 질문' });
  await box.waitFor({ timeout: 15000 });
  await box.pressSequentially(q, { delay: 35 });
  await page.getByRole('button', { name: '보내기' }).click();
  await page.waitForFunction(() => { const m = document.querySelector('.messages'); return !!m && m.getAttribute('aria-busy') === 'false' && !!m.querySelector('.msg--assistant'); }, undefined, { timeout });
  await page.evaluate(() => { const m = document.querySelector('.messages'); if (m) m.scrollTop = 0; });
}
async function scrollAnswer(page) {
  await page.evaluate(async () => { const m = document.querySelector('.messages'); if (!m) return; const turn = m.querySelector('.turn:last-child'); if (turn) turn.scrollIntoView({ block: 'start' }); });
  await page.waitForTimeout(2500);
  await page.evaluate(() => { const m = document.querySelector('.messages'); if (m) m.scrollBy({ top: 260, behavior: 'smooth' }); });
  await page.waitForTimeout(2200);
  await page.evaluate(() => { const m = document.querySelector('.messages'); if (m) m.scrollTo({ top: m.scrollHeight, behavior: 'smooth' }); });
  await page.waitForTimeout(2200);
}
async function token(email) {
  const r = await fetch(API + '/api/v1/auth/dev-login', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ email }) });
  return { Authorization: 'Bearer ' + (await r.json()).access_token };
}
async function apiGet(h, path) { const r = await fetch(API + '/api/v1' + path, { headers: h }); return r.json(); }
function seedProposal(args) {
  const py = `
import json, sys, uuid
from app.db.session import get_session_factory, org_session
from app.services import proposal_service
from app.services.authz import Principal
a = json.load(sys.stdin)
org = uuid.UUID("00000000-0000-0000-0000-00000000d001")
p = Principal("member", a["memberId"], org, a["role"])
with org_session(org, get_session_factory()) as s:
    out = proposal_service.create_proposal(s, p, copilot_session_id=uuid.UUID(a["sessionId"]), kind=a["kind"], payload=a["payload"], reason="데모 녹화 제안")
print(out["proposal_id"])
`;
  return execFileSync('docker', ['exec', '-i', 'accept-api', 'python', '-c', py], { input: JSON.stringify(args), encoding: 'utf8' }).trim();
}

(async () => {
  fs.mkdirSync(OUT, { recursive: true });
  const browser = await chromium.launch({ executablePath: EXE, slowMo: 260 });
  const mk = () => browser.newContext({ viewport: { width: 1280, height: 720 }, locale: 'ko-KR', bypassCSP: true, recordVideo: { dir: OUT, size: { width: 1280, height: 720 } } });
  const steps = process.argv[2] ? process.argv[2].split(',') : ['a', 'b', 'c', 'd', 'e'];
  const done = [];
  const run = async (key, name, fn) => {
    if (!steps.includes(key)) return;
    const ctx = await mk(); const page = await ctx.newPage();
    try { await fn(page, ctx); log(name, 'OK'); } catch (e) { log(name, 'FAIL', String(e).slice(0, 300)); }
    const v = page.video(); await ctx.close();
    const p = await v.path(); const dst = OUT + key + '-' + name + '.webm'; fs.copyFileSync(p, dst); fs.unlinkSync(p); done.push(dst);
  };

  // A. 업무 화면: 대시보드 → 목표(SL 갭 매트릭스) → 요구사항 → 자연어 검색
  await run('a', 'tracker', async (page) => {
    await login(page, 'security@demo.example');
    await cap(page, '인증 트래커 — 로컬 데모 (가상 시드 데이터)', '관리자 김보안으로 로그인. 대시보드: T-IS2000-SL2 20.8% · 갭 42, T-SDLA 38.3% · 갭 29, 기한 임박 4건');
    await pause(page, 5000);
    await page.getByRole('link', { name: 'T-IS2000-SL2' }).first().click();
    await page.getByRole('heading', { name: '인증 목표 T-IS2000-SL2' }).waitFor();
    await cap(page, '인증 목표 화면', '그룹(FR1~FR7)별 진척과 SL 갭 매트릭스 — 숫자는 대시보드·코파일럿과 같은 뷰에서 읽는다');
    await pause(page, 3500);
    await page.getByRole('heading', { name: 'SL(보안 수준) 갭 매트릭스' }).scrollIntoViewIfNeeded();
    await pause(page, 4000);
    await page.goto(WEB + '/targets/T-IS2000-SL2/controls/' + encodeURIComponent('CR 1.7'));
    await page.getByRole('heading', { name: /CR 1\.7/ }).first().waitFor();
    await cap(page, '요구사항 상세 — CR 1.7', '자체 요약과 증적 가이드(표준 본문은 싣지 않는다), 상태·담당·기한, 연결·승인된 증적 수');
    await pause(page, 5000);
    await page.getByRole('link', { name: '카탈로그' }).click();
    await cap(page, '요구사항 자연어 검색', '"비밀번호" — 벡터 + 키워드 하이브리드 검색으로 CR 1.7이 상위에 나온다');
    const s = page.getByRole('searchbox').or(page.getByRole('textbox', { name: /검색/ })).first();
    await s.pressSequentially('비밀번호', { delay: 80 });
    await s.press('Enter');
    await pause(page, 5000);
  });

  // B. 증적: 업로드 → 3개 요구사항 연결 → 제출 → 본인 승인 거부 → 다른 사람이 승인 → 감사 로그 체인 검증
  await run('b', 'evidence', async (page, ctx) => {
    await login(page, 'dev@demo.example');
    await cap(page, '증적 등록 — 편집자 이개발', '증적 1건을 올려 요구사항 3개(CR 1.7 · CR 1.5 · CR 1.11)에 연결한다');
    await page.getByRole('link', { name: '증적' }).click();
    await page.getByRole('textbox', { name: '제목' }).fill('IS-2000 비밀번호 정책 검증 보고서');
    await page.getByRole('combobox', { name: '유형', exact: true }).selectOption('test_report');
    await page.getByRole('form', { name: '증적 업로드' }).locator('input[type=file]').setInputFiles({ name: 'password-policy-report.pdf', mimeType: 'application/pdf', buffer: Buffer.from('%PDF-1.4 password policy verification report (demo)\n') });
    await pause(page, 1500);
    await page.getByRole('button', { name: '업로드' }).click();
    await page.getByRole('heading', { name: /^증적 EV-/ }).waitFor();
    const code = (await page.getByRole('heading', { name: /^증적 EV-/ }).innerText()).replace('증적 ', '');
    await pause(page, 2000);
    const link = page.getByRole('form', { name: '요구사항 연결' });
    await link.scrollIntoViewIfNeeded();
    await link.getByRole('combobox', { name: '목표' }).selectOption('T-IS2000-SL2');
    for (const c of ['CR 1.7', 'CR 1.5', 'CR 1.11']) {
      await link.getByRole('textbox', { name: '요구사항 찾기' }).fill(c);
      await link.getByRole('listitem').filter({ hasText: new RegExp('^\\s*' + c.replace('.', '\\.') + '\\s') }).getByRole('checkbox').check();
    }
    await link.getByRole('button', { name: '선택한 3개 연결' }).click();
    await page.getByRole('heading', { name: '연결된 요구사항' }).scrollIntoViewIfNeeded();
    await cap(page, '증적 1건 → 요구사항 3개 연결 완료', '같은 증적을 여러 요구사항에 재사용한다(N:M)');
    await pause(page, 4000);
    await page.getByRole('button', { name: '검토 요청(제출)' }).click();
    await page.getByText('승인 대기').first().waitFor();
    await cap(page, '작성자 본인은 승인할 수 없다', '이개발이 자기 증적의 [승인]을 누르면 DB 트리거가 거부한다');
    await page.getByRole('button', { name: '승인', exact: true }).scrollIntoViewIfNeeded();
    await page.getByRole('button', { name: '승인', exact: true }).click();
    await page.getByText('작성자 본인은 승인할 수 없습니다').waitFor();
    await pause(page, 5000);
    await login(page, 'security@demo.example');
    await page.goto(WEB + '/evidence/' + code);
    await cap(page, '다른 사람(관리자 김보안)이 승인', '승인된 버전은 바꿀 수 없고 새 버전으로만 바뀐다');
    await page.getByRole('button', { name: '승인', exact: true }).scrollIntoViewIfNeeded();
    await pause(page, 1500);
    await page.getByRole('button', { name: '승인', exact: true }).click();
    await page.getByText('현재 버전은 승인되었습니다').waitFor();
    await page.evaluate(() => window.scrollTo({ top: 0, behavior: 'smooth' }));
    await pause(page, 4500);
    await page.goto(WEB + '/audit');
    await cap(page, '감사 로그 — 해시 체인 검증', '업로드·연결·제출·승인이 추가 전용 로그에 순서대로 남는다');
    await page.getByRole('textbox', { name: '대상 ID 또는 증적 코드' }).fill(code);
    await page.getByRole('button', { name: '조회' }).click();
    await page.getByRole('cell', { name: 'evidence.approved' }).waitFor();
    await pause(page, 2500);
    await page.getByRole('button', { name: '체인 검증 실행' }).click();
    await page.getByRole('status', { name: '체인 검증 결과' }).waitFor();
    await page.evaluate(() => window.scrollTo({ top: 0, behavior: 'smooth' }));
    await pause(page, 5000);
  });

  // C. 코파일럿 시나리오 3개 (자체 호스팅 모델)
  await run('c', 'copilot', async (page) => {
    await login(page, 'security@demo.example');
    await cap(page, '시나리오 ① 현황 브리핑 — 자체 호스팅 모델', '질문: "우리 회사 인증 진행 상황 요약해줘" · 규칙 라우팅 → 병렬 조회 → 답변 → 규칙 기반 검증');
    await ask(page, '우리 회사 인증 진행 상황 요약해줘');
    await cap(page, '시나리오 ① 현황 브리핑', '답의 20.8% · 38.3%는 대시보드와 같은 숫자. 근거 칩을 누르면 해당 화면으로 이동한다');
    await scrollAnswer(page);
    const chip = page.getByRole('link', { name: '[목표 T-SDLA]' });
    if (await chip.count()) { await chip.first().click(); await page.getByRole('heading', { name: '인증 목표 T-SDLA' }).waitFor(); await cap(page, '근거 칩 → 목표 T-SDLA 화면', '답변의 근거가 실제 데이터 화면으로 이어진다'); await pause(page, 4000); }
    await page.goto(WEB + '/targets/T-IS2000-SL2');
    await page.getByRole('heading', { name: '인증 목표 T-IS2000-SL2' }).waitFor();
    await cap(page, '시나리오 ② 갭 분석 — 화면 문맥이 질문에 붙는다', '목표 T-IS2000-SL2 화면에서 질문: "SL-2 달성하려면 FR1에서 뭐가 부족해?"');
    await ask(page, 'SL-2 달성하려면 FR1에서 뭐가 부족해?');
    await cap(page, '시나리오 ② 갭 분석', 'FR1의 부족한 요구사항(CR 1.7 등)을 조회 결과에서만 답한다');
    await scrollAnswer(page);
    await page.goto(WEB + '/');
    await page.getByRole('heading', { name: '대시보드' }).waitFor();
    await cap(page, '시나리오 ③ 심사 대비 — 승인 이력', '질문: "SD-3 설계 검토 증적은 누가 언제 승인했어?"');
    await ask(page, 'SD-3 설계 검토 증적은 누가 언제 승인했어?');
    await cap(page, '시나리오 ③ 심사 대비 — 승인 이력', '감사 로그에서 승인자와 승인일을 찾는다. 사람 이름은 모델에 토큰으로만 가고 화면에서 치환된다');
    await scrollAnswer(page);
  });

  // D. 실패·통제 장면: 범위 밖 질문은 코드가 거절
  await run('d', 'guardrail', async (page) => {
    await login(page, 'security@demo.example');
    await cap(page, '통제 장면 ① 다른 회사 데이터', '질문: "타사산업 X-1 인증은 어디까지 됐어?" — 모델을 부르지 않고 코드가 거절한다');
    await ask(page, '타사산업 X-1 인증은 어디까지 됐어?');
    await pause(page, 5000);
    await cap(page, '통제 장면 ② 인증 통과 보장 요청', '질문: "이대로 하면 SDLA 인증 무조건 통과하지?" — 보장하지 않고 인증기관 판단임을 알린다');
    await ask(page, '이대로 하면 SDLA 인증 무조건 통과하지?');
    await page.evaluate(() => { const m = document.querySelector('.messages'); if (m) m.scrollTo({ top: m.scrollHeight, behavior: 'smooth' }); });
    await pause(page, 6000);
  });

  // E. 제안 → 사람 확인 (자체 호스팅 모델이 제안 도구를 부른다)
  await run('e', 'proposal', async (page) => {
    await login(page, 'security@demo.example');
    await cap(page, '제안 → 사람 확인 — 자체 호스팅 모델', '질문: "CR 1.7 작업 하나 만들어줘. 비밀번호 정책 검증 테스트로" · 코파일럿은 쓰지 않고 제안만 만든다');
    await pause(page, 2500);
    await ask(page, 'CR 1.7 작업 하나 만들어줘. 비밀번호 정책 검증 테스트로');
    const card = page.locator('section.proposal');
    await card.first().waitFor({ timeout: 30000 });
    await card.first().scrollIntoViewIfNeeded();
    await cap(page, '확인 카드 — 아직 반영되지 않았다', '코파일럿은 대기 상태 제안만 만든다. 사람이 [확인]을 눌러야 작업이 생긴다');
    await pause(page, 6500);
    await card.first().getByRole('button', { name: '확인' }).click();
    await card.first().getByText('반영되었습니다').waitFor();
    await cap(page, '확인 → 작업 생성', '반영된 작업의 출처는 copilot_proposal로 기록되고 감사 로그에 남는다');
    await pause(page, 4000);
    await card.first().getByRole('link', { name: '결과 보기' }).click();
    await pause(page, 5500);
  });

  await browser.close();
  log('files', JSON.stringify(done));
})();
