// Browser smoke test against the local app. API responses are intercepted fakes.
const fs = require('fs');
const os = require('os');
const path = require('path');
const {spawn} = require('child_process');
const delay = ms => new Promise(resolve => setTimeout(resolve, ms));

async function main() {
  const chatgptMode = process.argv.includes('--chatgpt');
  const profile = fs.mkdtempSync(path.join(os.tmpdir(), 'research-agent-browser-'));
  const chrome = process.env.CHROME_PATH || 'C:/Program Files/Google/Chrome/Application/chrome.exe';
  const browser = spawn(chrome, ['--headless=new', '--disable-gpu', '--no-first-run',
    '--remote-debugging-port=0', '--user-data-dir=' + profile, 'about:blank'], {windowsHide: true, stdio: 'ignore'});
  let socket;
  try {
    let port;
    for (let i = 0; i < 100 && !port; i++) {
      try { port = fs.readFileSync(path.join(profile, 'DevToolsActivePort'), 'utf8').split('\n')[0]; } catch {}
      if (!port) await delay(100);
    }
    if (!port) throw Error('Chrome did not start');
    const tabs = await (await fetch('http://127.0.0.1:' + port + '/json/list')).json();
    socket = new WebSocket(tabs.find(tab => tab.type === 'page' && tab.url === 'about:blank').webSocketDebuggerUrl);
    await new Promise((resolve, reject) => { socket.onopen = resolve; socket.onerror = reject; });
    let seq = 0;
    const pending = new Map();
    let unloadDialog;
    socket.onmessage = ({data}) => {
      const message = JSON.parse(data), handler = pending.get(message.id);
      if (message.method === 'Page.javascriptDialogOpening') unloadDialog = message.params;
      if (!handler) return;
      pending.delete(message.id);
      if (message.error) handler.reject(Error(JSON.stringify(message.error)));
      else handler.resolve(message.result);
    };
    const cdp = (method, params = {}) => new Promise((resolve, reject) => {
      const id = ++seq;
      const timeout = setTimeout(() => {
        pending.delete(id);
        reject(Error('Chrome did not respond to ' + method));
      }, 15000);
      pending.set(id, {
        resolve: value => { clearTimeout(timeout); resolve(value); },
        reject: error => { clearTimeout(timeout); reject(Error(method + ': ' + error.message)); },
      });
      socket.send(JSON.stringify({id, method, params}));
    });
    async function evaluate(expression) {
      const result = await cdp('Runtime.evaluate', {expression, returnByValue: true, awaitPromise: true});
      if (result.exceptionDetails) throw Error(JSON.stringify(result.exceptionDetails));
      return result.result.value;
    }
    async function until(expression) {
      for (let i = 0; i < 100; i++) { if (await evaluate(expression)) return; await delay(100); }
      throw Error('Timed out: ' + expression);
    }
    async function checkModelPicker(id, count, chooseByClick = false) {
      const input = `document.getElementById(${JSON.stringify(id)})`;
      const menu = `document.getElementById(${JSON.stringify(id + '-options')})`;
      const options = `${menu}.querySelectorAll('.model-option')`;
      const key = name => `${input}.dispatchEvent(new KeyboardEvent('keydown', {key: '${name}'}))`;
      const search = term => `${input}.value=${JSON.stringify(term)};${input}.dispatchEvent(new Event('input'))`;
      await evaluate(`${input}.focus();${input}.click()`);
      await until(`!${menu}.hidden && ${options}.length===${count}`);
      await evaluate(search('MODEL-149'));
      if (!await evaluate(`${options}.length===1 && ${options}[0].textContent.startsWith('model-149')`)) {
        throw Error('Search did not filter ' + id);
      }
      await evaluate(chooseByClick ? `${options}[0].click()` : key('Enter'));
      const value = await evaluate(`${input}.value`);
      if (!value.startsWith('model-149') || !await evaluate(`${menu}.hidden`)) throw Error('Selection failed for ' + id);
      await evaluate(`${input}.click();${search('no-match')}`);
      if (!await evaluate(`!${menu}.hidden && ${options}.length===0 && ${menu}.textContent.includes('没有匹配')`)) {
        throw Error('Missing empty search result for ' + id);
      }
      await evaluate(key('Escape'));
      if (!await evaluate(`${menu}.hidden && ${input}.value===${JSON.stringify(value)}`)) {
        throw Error('Cancel changed the chosen model for ' + id);
      }
      await evaluate(`${input}.parentElement.querySelector('.model-toggle').click()`);
      await until(`!${menu}.hidden && ${options}.length===${count}`);
      await evaluate(key('ArrowUp'));
      if (!await evaluate(`document.getElementById(${input}.getAttribute('aria-activedescendant')).textContent.startsWith('model-148')`)) {
        throw Error('Arrow key did not move the highlight for ' + id);
      }
      await evaluate(key('Escape'));
    }
    async function cancelTabClose(status) {
      await cdp('Input.dispatchMouseEvent', {type: 'mousePressed', x: 2, y: 2, button: 'left', clickCount: 1});
      await cdp('Input.dispatchMouseEvent', {type: 'mouseReleased', x: 2, y: 2, button: 'left', clickCount: 1});
      await until('navigator.userActivation.hasBeenActive');
      unloadDialog = null;
      const closing = cdp('Page.close');
      for (let i = 0; i < 50 && !unloadDialog; i++) await delay(100);
      if (unloadDialog?.type !== 'beforeunload') throw Error('Missing native close confirmation for ' + status);
      await cdp('Page.handleJavaScriptDialog', {accept: false});
      await closing;
      await until(`document.getElementById('run-status').dataset.status===${JSON.stringify(status)}`);
    }
    const fixture = (chatgptMode = false) => {
      const chatgptReference = '@syzygy-chatgpt:' + 'a'.repeat(32);
      let chatgptConnected = chatgptMode && localStorage.getItem('chatgpt-test-selected') === 'true';
      if (chatgptMode) window.open = () => ({opener: null, location: {href: 'about:blank'}, closed: false, close() { this.closed = true; }});
      const id = 'a'.repeat(32);
      let status = localStorage.getItem('pause-ui-status') || 'running';
      let faulted = false;
      let pauseMode = 'quick';
      const actorModes = {};
      const hints = [];
      const failedAgents = ['main', 'literature', 'worker-1', 'verifier-worker-1', 'paper', 'paper-section-1', 'paper-verifier',
        'main-review-worker-1', 'main-review-worker-2', 'verifier-worker-1-part-A', 'verifier-worker-2-part-B'];
      const retried = new Set();
      window.testCalls = [];
      window.fetch = async (url, options = {}) => {
        const route = new URL(url, location.href).pathname;
        let result;
        if (route === '/api/default-connections') result = {};
        else if (route === '/api/chatgpt/status') result = {connected: chatgptConnected,
          reference: chatgptConnected ? chatgptReference : null, email: 'test@example.invalid',
          base_url: 'https://api.openai.com/v1', pending: false, login_status: chatgptConnected ? 'completed' : 'idle'};
        else if (route === '/api/chatgpt/connect') {
          chatgptConnected = true;
          localStorage.setItem('chatgpt-test-selected', 'true');
          result = {url: 'https://auth.openai.com/api/accounts/authorize?test=1'};
        } else if (route === '/api/chatgpt/use-api') {
          chatgptConnected = false;
          localStorage.setItem('chatgpt-test-selected', 'false');
          result = {ok: true};
        }
        else if (route === '/api/models') result = {models: Array.from({length: 150}, (_, i) => ({id: 'model-' + String(i).padStart(3, '0'), kind: 'text', capabilities: {responses: true, web: true}}))};
        else if (route === '/api/runs') result = {history_management: true, runs: [{id,
          title: '暂停与恢复界面测试', status, created: '2026-11-18T05:00:00+00:00',
          resumable: status === 'paused', deletable: status === 'paused'}]};
        else if (route === '/api/runs/' + id + '/pause') {
          pauseMode = JSON.parse(options.body).mode;
          if (pauseMode !== 'quick') throw Error('Expected quick pause');
          window.testCalls.push('pause'); status = 'pausing';
          setTimeout(() => { status = 'paused'; localStorage.setItem('pause-ui-status', status); }, 100);
          result = {ok: true};
        } else if (route === '/api/runs/' + id + '/resume') {
          window.testCalls.push('resume'); status = 'running';
          faulted = true;
          localStorage.setItem('pause-ui-status', status); result = {id};
        } else if (route === '/api/runs/' + id + '/retry') {
          const body = JSON.parse(options.body);
          if (!['verifier-worker-1', 'main-review-worker-1'].includes(body.actor) || body.retry_token !== 'b'.repeat(32)) throw Error('Wrong retry target');
          window.testCalls.push('retry:' + body.actor);
          if (body.actor === 'main-review-worker-1') retried.add(body.actor);
          else faulted = false;
          result = {id, accepted: true};
        } else if (route === '/api/runs/' + id + '/actor-pause') {
          const {actor, mode} = JSON.parse(options.body);
          window.testActorCalls = [...(window.testActorCalls || []), [actor, mode].join(':')];
          if (mode === 'resume') delete actorModes[actor];
          else actorModes[actor] = mode;
          result = {ok: true};
        } else if (route === '/api/runs/' + id + '/guidance') {
          const body = JSON.parse(options.body);
          result = {id: 'H-' + (hints.length + 1), ...body, worker_rounds: {'worker-2': 4}};
          hints.push(result);
        } else if (route === '/api/runs/' + id) result = {id, title: '暂停与恢复界面测试', status,
          pause_supported: true, resumable: status === 'paused', worker_rounds: {'worker-1': 2, 'worker-2': 3},
          pause_modes: ['quick', 'finish'], pause_mode: pauseMode, pause_summary_seconds: 20,
          actor_pause_controls: status === 'running'
            ? Object.fromEntries(['worker-1', 'worker-2', 'verifier-worker-1', 'verifier-worker-2', 'paper'].map(actor =>
                [actor, {mode: actorModes[actor], status: actorModes[actor] ? 'paused' : 'ready'}]))
            : {},
          retry_supported: true,
          user_guidance: hints, guidance_available: true,
          verification_graphs: {'worker-1': {units: {A: {id:'A',title:'前提',status:'pass',depends_on:[],mode:'check'},
            B: {id:'B',title:'推导',status:'pending',depends_on:['A'],mode:'check'},
            P: {id:'P',title:'原目标',status:'pending',depends_on:['A','B'],mode:'join'}}}},
          retry_actions: faulted ? Object.fromEntries(failedAgents.filter(actor => !retried.has(actor)).map(actor => [actor,
            {target: actor === 'worker-1' ? 'verifier-worker-1' : actor, token: 'b'.repeat(32), available: true,
              stage: actor.includes('verifier') || actor.startsWith('main-review-') || actor === 'worker-1' ? 'verifier' : 'worker'}])) : {},
          actors: {...Object.fromEntries((faulted ? failedAgents : []).map(actor => [actor,
              {status: 'error', message: '模型调用暂时失败，可重试。'}])),
            'worker-1': {label: '正向证明', status: faulted ? 'error' : status === 'paused' ? 'paused' : 'running',
              message: faulted ? '验证未完成，提交已保存。' : '正式段落与续接笔记已保存。'},
            'worker-2': {label: '反向检验', status: status === 'paused' ? 'paused' : 'running', message: '独立路线继续研究。'},
            ...Object.fromEntries([1, 2].map(number => {
              const actor = 'main-review-worker-' + number;
              return [actor, {label: '主 Agent · Worker ' + number + ' 核验规划',
                status: status === 'paused' ? 'paused' : faulted && !retried.has(actor) ? 'error' : 'running',
                message: '第 ' + number + ' 条路线正在规划，输出上限 38,000 tokens。'}];
            }))},
          events: [
            {seq: 1, time: '2026-11-18T05:01:00+00:00', actor: 'main-review-worker-1', status: 'done', message: '主 Agent 已规划核验。',
              review_plan: {rationale: '按本次证明的前提和推导分别审查。', units: {U1: {id: 'U1', title: '代数恒等式', question: '独立复算关键恒等式。', output_tokens: 8000, obligation_ids: ['O1'], depends_on: []}}}},
            {seq: 2, time: '2026-11-18T05:02:00+00:00', actor: 'verifier-worker-1-part-U1', status: 'done', message: '分项通过。',
              unit_review: {feedback: '已逐项复算。', findings: [{obligation_id: 'O1', evidence: '关键恒等式与定义域已复核。'}], conditional_on: []}},
            {seq: 3, time: '2026-11-18T05:03:00+00:00', actor: 'verifier-worker-1', label: '整体审查 · 正向证明', status: 'running', message: '独立检查完整原文与逻辑衔接。'},
          ], facts: [], literature: {}, memory: {}, artifacts: []};
        else throw Error('Unexpected API request: ' + route);
        return new Response(JSON.stringify(result), {headers: {'Content-Type': 'application/json'}});
      };
    };
    await cdp('Page.enable');
    await cdp('Page.bringToFront');
    await cdp('Page.addScriptToEvaluateOnNewDocument', {source: '(' + fixture.toString() + ')(' + chatgptMode + ')'});
    await cdp('Emulation.setDeviceMetricsOverride', {width: 1440, height: 1000, deviceScaleFactor: 1, mobile: false});
    await cdp('Page.navigate', {url: process.argv[2] || 'http://127.0.0.1:8765/'});
    await until("document.getElementById('pause-run') && !document.getElementById('pause-run').hidden");
    if (!await evaluate("document.querySelectorAll('.role-row').length===6")) throw Error('Expected 6 role rows (5 core + optional Coordinator)');
    if (!await evaluate("document.querySelectorAll('.main-review-line').length===2 && [...document.querySelectorAll('.actor header strong')].filter(title=>title.textContent==='主Agent').length===1 && ![...document.querySelectorAll('.actor header strong')].some(title=>title.textContent.includes('核验规划'))")) {
      throw Error('Both planning tasks must be displayed inside the existing main Agent card');
    }
    if (!await evaluate("document.querySelectorAll('.model-picker input[role=combobox]').length===7 && !document.querySelector('.model-picker select')")) {
      throw Error('All seven model pickers need a single editable control');
    }
    if (chatgptMode) {
      await evaluate("document.getElementById('connect-chatgpt').click()");
      await until("document.getElementById('connect-chatgpt').getAttribute('aria-pressed')==='true' && !document.getElementById('connect-chatgpt').disabled");
      if (!await evaluate("document.getElementById('api-key').value==='@syzygy-chatgpt:'+'a'.repeat(32) && document.getElementById('api-base').value==='https://api.openai.com/v1'")) {
        throw Error('ChatGPT connection did not select the existing API panel');
      }
    } else await evaluate("document.getElementById('api-key').value='fake-key-12345'");
    await evaluate("document.getElementById('probe-models').checked=false;document.getElementById('fetch-models').click()");
    await until("!document.getElementById('model-main').disabled");
    for (const role of ['main','literature','worker','verifier','paper']) {
      await checkModelPicker('model-' + role, 150);
      if (!await evaluate(`document.getElementById('effort-${role}').querySelector('option[value=max]')!==null`)) {
        throw Error('Missing max effort for ' + role);
      }
    }
    // Coordinator must default to empty (user selects explicitly) and have 151 options (disabled + 150 models)
    if (!await evaluate("document.getElementById('model-coordinator').value===''")) {
      throw Error('Coordinator model must default to blank for user choice');
    }
    await checkModelPicker('model-coordinator', 151, true);
    // Verify bottom picker dropdown stays visible inside viewport (auto-flip / fixed positioning)
    await evaluate("const p=document.getElementById('model-paper');p.scrollIntoView({block:'end'});p.focus();p.click();");
    const menuVisible = await evaluate("(() => { const m = document.getElementById('model-paper-options'); const r = m.getBoundingClientRect(); return !m.hidden && r.height >= 100 && r.top >= 0 && r.bottom <= window.innerHeight + 1; })()");
    if (!menuVisible) throw Error('Bottom model picker dropdown was clipped outside viewport');
    await evaluate("document.getElementById('model-paper').blur()");
    await evaluate("document.getElementById('search-panel').open=true;document.getElementById('search-base').value='https://search.example.com/v1';document.getElementById('search-key').value='fake-key-12345';document.getElementById('fetch-search-models').click()");
    await until("!document.getElementById('search-model').disabled");
    await checkModelPicker('search-model', 151, true);
    await evaluate("document.getElementById('tab-guidance').click()");
    await until("!document.getElementById('guidance-fields').disabled && document.querySelectorAll('#guidance-fields input[type=radio]').length===4");
    await evaluate("document.querySelector('#guidance-fields input[value=direction]').click();document.getElementById('guidance-content').value='下一轮尝试直接构造';document.getElementById('guidance-send').click()");
    await until("document.getElementById('guidance-list').textContent.includes('H-1 · 调整方向') && document.getElementById('guidance-list').textContent.includes('反向检验 · 第 4 轮')");
    if (!await evaluate("document.getElementById('guidance-content').value===''")) throw Error('Saved guidance did not clear the form');
    await evaluate("document.getElementById('tab-facts').click()");
    if (!await evaluate("document.querySelector('.dependency-map').textContent.includes('A（通过） → B') && document.querySelector('.dependency-map').textContent.includes('父目标衔接审查')")) throw Error('Dependency links missing');
    await until("document.getElementById('event-list').textContent.includes('查看主Agent核验计划') && document.getElementById('event-list').textContent.includes('查看分项核验依据')");
    await evaluate("[...document.querySelectorAll('.event-detail')].forEach(details=>details.open=true)");
    if (!await evaluate("document.getElementById('event-list').textContent.includes('关键恒等式与定义域已复核') && document.getElementById('event-list').textContent.includes('Verifier 1 正向证明') && document.getElementById('event-list').textContent.includes('独立检查完整原文与逻辑衔接')")) {
      throw Error('Review plan, evidence and whole-review stage must remain visible');
    }
    if (!await evaluate("!document.getElementById('pause-options').hidden && document.getElementById('pause-mode').value==='quick'")) {
      throw Error('Quick pause should be the default');
    }
    await evaluate("document.getElementById('pause-mode').value='finish';document.getElementById('pause-mode').dispatchEvent(new Event('change'))");
    if (!await evaluate("document.getElementById('pause-run').textContent==='保存后暂停'")) throw Error('Finish mode label missing');
    await evaluate("document.getElementById('pause-mode').value='quick';document.getElementById('pause-mode').dispatchEvent(new Event('change'))");
    await evaluate("document.getElementById('pause-run').click()");
    await until("document.getElementById('run-status').dataset.status==='paused' && !document.getElementById('resume-run').hidden");
    const paused = await evaluate("({help:document.getElementById('pause-help').textContent, enabled:!document.getElementById('resume-run').disabled, rounds:document.getElementById('actor-list').textContent,calls:testCalls.slice()})");
    if (!paused.enabled || paused.calls.join() !== 'pause' || !paused.rounds.includes('第 2 轮')) throw Error(JSON.stringify(paused));
    await cdp('Page.reload');
    await until("document.getElementById('run-status').dataset.status==='paused' && !document.getElementById('resume-run').hidden");
    await cdp('Page.bringToFront');
    if (chatgptMode) {
      await until("document.getElementById('connect-chatgpt').getAttribute('aria-pressed')==='true'");
      if (!await evaluate("document.getElementById('api-key').value==='@syzygy-chatgpt:'+'a'.repeat(32)")) throw Error('ChatGPT connection not restored after reload');
    }
    const screenshot = path.join(os.tmpdir(), 'research-agent-pause-ui.png');
    const shot = await cdp('Page.captureScreenshot', {captureBeyondViewport: true});
    fs.writeFileSync(screenshot, Buffer.from(shot.data, 'base64'));
    await evaluate("document.getElementById('resume-run').click()");
    await until("document.getElementById('run-status').dataset.status==='running' && !document.getElementById('pause-run').hidden");
    const calls = await evaluate('testCalls.slice()');
    if (calls.join() !== 'resume') throw Error(JSON.stringify(calls));
    await until("document.querySelectorAll('.actor-retry').length===11");
    if (!await evaluate("document.querySelectorAll('.unit-review-line').length===2 && [...document.querySelectorAll('.actor header strong')].filter(title=>/^Verifier [12] /.test(title.textContent)).length===2 && ![...document.querySelectorAll('.actor header strong')].some(title=>title.textContent.includes('核验分项'))")) {
      throw Error('Unit tasks must be grouped under the two route verifier cards');
    }
    if (!await evaluate("document.querySelectorAll('.paper-progress-card').length===1 && document.querySelectorAll('.paper-progress-card .paper-progress-line .actor-retry').length===2 && [...document.querySelectorAll('.actor header strong')].filter(title=>title.textContent==='论文Agent').length===1")) {
      throw Error('Paper writing and review must share one card and preserve their retry buttons');
    }
    const enabled = await evaluate("[...document.querySelectorAll('.actor-retry')].every(button=>!button.disabled)");
    if (!enabled) throw Error('Retry buttons should be enabled for failed agents');
    if (!await evaluate("[...document.querySelectorAll('.actor')].find(card=>card.querySelector('header strong').textContent==='主Agent').querySelectorAll('.main-review-line .actor-retry').length===2")) {
      throw Error('Each failed planning task needs its own retry action within the main card');
    }
    const planningScreenshot = path.join(os.tmpdir(), 'research-agent-grouped-planning-ui.png');
    const planningShot = await cdp('Page.captureScreenshot', {captureBeyondViewport: true});
    fs.writeFileSync(planningScreenshot, Buffer.from(planningShot.data, 'base64'));
    await evaluate("document.querySelector('.main-review-line .actor-retry').click()");
    await until("document.querySelectorAll('.actor-retry').length===10");
    if (!await evaluate("[...document.querySelectorAll('.main-review-line')].find(line=>line.textContent.includes('Worker 2')).querySelector('.actor-retry')!==null")) {
      throw Error('Retrying one plan must preserve the other plan retry action');
    }
    await evaluate("[...document.querySelectorAll('.actor-retry')].find(button=>button.getAttribute('aria-label')==='Verifier 1 正向证明重新验证').click()");
    await until("document.querySelectorAll('.actor-retry').length===0");
    const finalCalls = await evaluate('testCalls.slice()');
    if (finalCalls.join() !== 'resume,retry:main-review-worker-1,retry:verifier-worker-1') throw Error(JSON.stringify(finalCalls));
    const otherRunning = await evaluate("[...document.querySelectorAll('.actor')].some(card=>card.textContent.includes('反向检验')&&card.dataset.status==='running')");
    if (!otherRunning) throw Error('Other worker should remain running');
    for (const [actor, mode] of [['worker-2', 'finish'], ['verifier-worker-2', 'quick'], ['paper', 'finish']]) {
      const card = `document.querySelector('.actor[data-actor="${actor}"]')`;
      await evaluate(`${card}.querySelector('[data-pause-mode="${mode}"]').click()`);
      await until(`${card}.dataset.status==='paused' && ${card}.querySelector('[data-pause-mode=resume]')`);
      if (!await evaluate("document.getElementById('run-status').dataset.status==='running'")) {
        throw Error('Actor pause changed the project status');
      }
      await evaluate(`${card}.querySelector('[data-pause-mode=resume]').click()`);
      await until(`${card}.querySelector('[data-pause-mode=finish]') && ${card}.querySelector('[data-pause-mode=quick]')`);
    }
    const actorCalls = await evaluate("window.testActorCalls.join(',')");
    if (actorCalls !== 'worker-2:finish,worker-2:resume,verifier-worker-2:quick,verifier-worker-2:resume,paper:finish,paper:resume') {
      throw Error('Actor controls routed to the wrong target: ' + actorCalls);
    }
    await cancelTabClose('running');
    await evaluate("document.getElementById('new-run').click()");
    await until("document.getElementById('run-status').dataset.status==='idle'");
    await cancelTabClose('idle');
    console.log(JSON.stringify({chatgpt: chatgptMode, pause: true, reload: true, resume: true, agentRetry: true, independentRounds: true,
      groupedMainPlanning: true, independentPlanRetries: true, actorPause: true, guidance: true, closeConfirmation: true, screenshot, planningScreenshot}));
  } finally {
    if (socket) socket.close();
    browser.kill();
    await delay(500);
    // Verify the exact temporary profile stays under the system temp directory.
    const resolved = path.resolve(profile);
    if (path.dirname(resolved) === path.resolve(os.tmpdir()) && path.basename(resolved).startsWith('research-agent-browser-')) {
      fs.rmSync(resolved, {recursive: true, force: true, maxRetries: 5, retryDelay: 200});
    }
  }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
