// Run via scripts/check_miniwob.py, outside Pi. These fixed seed-2 cases exercise the
// page's grading handlers, not whether a real user can reach the state. Never set rewards.
const { firefox } = require('playwright');
const readline = require('node:readline');
async function exercise([task, good]) {
  const el = s => document.querySelector(s), all = s => [...document.querySelectorAll(s)];
  const click = e => e.dispatchEvent(new MouseEvent('click', {bubbles:true}));
  const choose = (sel, text) => click(all(sel).find(e => (e.textContent === text) === good));
  const q = el('#query').innerText;
  const wait = ms => new Promise(r=>setTimeout(r,ms));
  switch(task) {
    case 'click-color': return click(all('.color').find(e => (e.dataset.color===el('#query-color').style.backgroundColor)===good));
    case 'click-shades': all('#area span').filter(e=>(e.dataset.color==='green')===good).forEach(click);break;
    case 'click-shape': return choose('svg text','9');
    case 'count-shape': return choose('#count-buttons button','0');
    case 'count-sides': return choose('#form button','6');
    case 'identify-shape': return choose('#area-buttons button','Letter');
    case 'grid-coordinate': return click(document.getElementById(good?'(-1,1)':'(0,0)'));
    case 'visual-addition': el('#math-answer').value=good?all('.addition-block').length:0;break;
    case 'number-checkboxes': all('#area input').forEach((e,i)=>e.checked=Boolean(PATTERNS[3].flat()[i])===good);break;
    case 'click-pie': {
      click(el('#wheelnav-divWheel-spreadertitle'));
      await wait(900);
      const label = all('svg text[id*="-title-"]').find(e => (e.textContent === 'f') === good);
      return label.dispatchEvent(new MouseEvent('mouseup', {bubbles: true}));
    }
    case 'drag-circle':case 'drag-single-shape':el('svg circle').setAttribute('transform',good?'translate(20,0)':'translate(-20,0)');break;
    case 'drag-items':case 'drag-items-grid': {
      const grid=task.endsWith('grid'), item=$('#sortable li').eq(grid?5:3), list=$('#sortable');
      list.sortable('option','start')(null,{item});item.detach();
      if(good) { if(grid)item.insertBefore(list.children().last());else list.prepend(item); } else list.append(item);
      return list.sortable('option','stop')(null,{item});
    }
    case 'drag-sort-numbers':all('#sortable li').sort((a,b)=>(+a.textContent-b.textContent)*(good?1:-1)).forEach(e=>el('#sortable').append(e));break;
    case 'use-slider-2':[6,6,good?0:1].forEach((n,i)=>$('#slider-'+(i+1)).slider('value',n));break;
    case 'use-spinner':el('#spinner').value=good?-3:3;break;
    case 'resize-textarea':el('#tt').style.width=good?'12px':'300px';break;
    case 'highlight-text-2':window.getSelection().selectAllChildren(all('#randomText p')[good?1:0]);break;
    case 'scroll-text-2':el('textarea').scrollTop=good?1e5:0;break;
    case 'button-delay':click(el('#subbtn'));await wait(good?2000:50);return click(el('#subbtn2'));
    case 'click-collapsible-2':case 'click-tab-2-hard':return choose('.alink',q.split('"')[1]);
    case 'click-menu':return $('#menu').menu('option','select')(null,{item:$('.ui-menu-item-wrapper').filter((i,e)=>e.textContent===(good?'Tammara':'Ginni')).parent()});
    case 'click-dialog-2':return choose('.ui-dialog-buttonpane button','OK');
    case 'enter-text-dynamic':el('#tt').value=good?'zq':'wrong';break;
    case 'read-table-2':el('#tt1').value=good?'red':'green';el('#tt2').value='Vietnamese';break;
    case 'choose-date':$('#datepicker').datepicker('setDate',good?'05/15/2016':'05/16/2016');break;
    case 'form-sequence-3':el('#dropdown').value='5ft 10in';return choose('#buttons button','No');
    case 'click-checkboxes-large': {
      const names = q.split(' and click')[0].slice(7).split(', ');
      for (const label of all('#area label')) {
        if (names.includes(label.textContent.trim()) === good) label.querySelector('input').click();
      }
      break;
    }
    default:throw Error(task);
  }
  click(el('#subbtn, #submit, #area button'));
}
(async () => {
  const browser = await firefox.launch();
  try {
    for await (const line of readline.createInterface({input: process.stdin})) {
      const [url, task, good] = JSON.parse(line);
      const page = await browser.newPage();
      try {
        await page.goto(url);
        await page.evaluate(exercise, [task, good]);
        await page.waitForFunction(() => WOB_DONE_GLOBAL, null, {timeout: 3000});
        const native = await page.evaluate(() => [WOB_RAW_REWARD_GLOBAL, WOB_REWARD_GLOBAL, WOB_EPISODE_ID]);
        console.log(JSON.stringify(native));
      } finally {
        await page.close();
      }
    }
  } finally {
    await browser.close();
  }
})();
