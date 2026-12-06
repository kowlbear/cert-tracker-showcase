// 코파일럿 답변 턴 캡처(재사용용): 인수 환경(web 8013, tracker_accept)에서 질문을 보내고 마지막 턴(질문+답변)만 찍는다.
// 데이터를 바꾸는 확인 클릭은 하지 않는다(제안 카드는 대기 상태로만 찍는다).
// 사용: node portfolio/demo/capture_turns.js [접두사=deck7b] [시나리오 키(쉼표)=s1,s2,s5,s3,s6,full]  (full = 1440px 전체 화면)
// 크기: 기존 deck-*-turn.png 와 같게 패널 폭 360px · deviceScaleFactor 2 (결과 폭 634px).
const { chromium } = require('../../tests/acceptance/node_modules/playwright');
const path = require('path');
const fs = require('fs');
const WEB = process.env.CAPTURE_WEB || 'http://127.0.0.1:8013';
const OUT = process.env.CAPTURE_OUT || path.join(__dirname, '../captures');
const EXE = process.env.DEMO_CHROME || undefined;
const prefix = process.argv[2] || 'deck7b';
const keys = (process.argv[3] || 's1,s2,s5,s3,s6,full').split(',');

const SCENES = {
  s1: { file: 's1-briefing-turn', q: '우리 회사 인증 진행 상황 요약해줘', at: '/' },
  s2: { file: 's2-gaps-turn', q: 'SL-2 달성하려면 FR1에서 뭐가 부족해?', at: '/targets/T-IS2000-SL2' },
  s5: { file: 's5-audit-turn', q: 'SD-3 설계 검토 증적은 누가 언제 승인했어?', at: '/' },
  s3: { file: 's3-explain-turn', q: 'SVV-3 취약점 테스트는 어떤 증적을 준비해야 해?', at: '/' },
  full: { file: 'full-dashboard-copilot', q: '우리 회사 인증 진행 상황 요약해줘', at: '/', fullPage: true },
  s6: { file: 's6-proposal-card', q: 'CR 1.7 작업 하나 만들어줘. 비밀번호 정책 검증 테스트로', at: '/', card: true },
};

async function login(page, email) {
  await page.goto(WEB + '/login');
  await page.evaluate(() => { try { sessionStorage.clear(); } catch (e) {} });
  await page.goto(WEB + '/login');
  await page.getByRole('textbox', { name: '이메일' }).fill(email);
  await page.getByRole('button', { name: '로그인' }).click();
  await page.getByRole('heading', { name: '대시보드' }).waitFor();
}

(async () => {
  const browser = await chromium.launch({ executablePath: EXE });
  for (const k of keys) {
    const sc = SCENES[k];
    if (!sc) { console.log('알 수 없는 시나리오', k); continue; }
    // 메시지 영역이 스크롤되지 않도록 세로를 크게 잡는다(max-height 55vh)
    const ctx = await browser.newContext({ viewport: sc.fullPage ? { width: 1440, height: 1100 } : { width: 1280, height: 3000 }, deviceScaleFactor: 2, locale: 'ko-KR' });
    const page = await ctx.newPage();
    try {
      await login(page, 'security@demo.example'); // 관리자 김보안
      if (sc.at !== '/') {
        await page.goto(WEB + sc.at);
        await page.getByRole('heading', { name: '인증 목표 T-IS2000-SL2' }).waitFor();
      }
      const box = page.getByRole('textbox', { name: '코파일럿에 질문' });
      await box.waitFor({ timeout: 15000 });
      await box.fill(sc.q);
      await page.getByRole('button', { name: '보내기' }).click();
      await page.waitForFunction(() => { const m = document.querySelector('.messages'); return !!m && m.getAttribute('aria-busy') === 'false' && !!m.querySelector('.msg--assistant'); }, undefined, { timeout: 240000 });
      let noCard = false; // 카드가 안 뜨면 그 상태 그대로 -nocard 로 남긴다(실패를 숨기지 않는다)
      if (sc.card) { try { await page.locator('section.proposal').first().waitFor({ timeout: 15000 }); } catch (e) { noCard = true; console.log(k, '확인 카드가 뜨지 않았다'); } }
      await page.waitForTimeout(800);
      if (sc.fullPage) { // 전체 화면(왼쪽 대시보드 + 오른쪽 코파일럿 답변)
        // 답 턴의 시작(질문 말풍선)이 보이도록 메시지 영역을 스크롤한다
        await page.evaluate(() => { const u = [...document.querySelectorAll('.messages .msg--user')].pop(); if (u) u.scrollIntoView({ block: 'start' }); });
        await page.waitForTimeout(500);
        const dst = path.join(OUT, `${prefix}-${sc.file}.png`);
        await page.screenshot({ path: dst });
        console.log('저장', dst);
        await ctx.close();
        continue;
      }
      const clip = await page.evaluate(() => {
        const u = [...document.querySelectorAll('.messages .msg--user')].pop();
        const a = [...document.querySelectorAll('.messages .msg--assistant')].pop();
        const r1 = u.getBoundingClientRect(), r2 = a.getBoundingClientRect();
        return { x: Math.min(r1.left, r2.left), y: r1.top, width: Math.max(r1.width, r2.width), height: r2.bottom - r1.top };
      });
      const dst = path.join(OUT, `${prefix}-${sc.file}${noCard ? '-nocard' : ''}.png`);
      fs.mkdirSync(OUT, { recursive: true });
      await page.screenshot({ path: dst, clip });
      console.log('저장', dst);
    } catch (e) {
      console.log(k, '실패', String(e).slice(0, 300));
    }
    await ctx.close();
  }
  await browser.close();
})();
