// Automatic browser regression checks for the production bundle, using real HTTP.
const pause = ms => new Promise(resolve => setTimeout(resolve,ms));
async function waitFor(predicate, name) {
  for (let i = 0; i < 300; i++) {
    if (predicate()) return;
    await pause(100);
  }
  throw Error(name);
}
async function exercise(width, item) {
  const frame = document.createElement('iframe');
  frame.width = width;
  frame.height = 844;
  frame.src = '/frame';
  document.body.append(frame);
  const w = frame.contentWindow;
  const get = s => w.document.querySelector(s);
  const has = s => w.document.body?.innerText.includes(s);
  const button = label => [...w.document.querySelectorAll('button,summary')].find(el =>
    el.getClientRects().length && el.innerText.trim().startsWith(label));
  const set = (s,v) => {
    const field = get(s);
    Object.getOwnPropertyDescriptor(Object.getPrototypeOf(field),'value').set.call(field,v);
    field.dispatchEvent(new w.Event('input',{bubbles:true}));
  };
  const upload = file => {
    const dt = new w.DataTransfer();
    dt.items.add(file);
    const field = get('input[type=file]');
    field.files = dt.files;
    field.dispatchEvent(new w.Event('change',{bubbles:true}));
  };
  const passed = [];
  async function verify(name, predicate) {
    item.textContent = width+'px • '+passed.length+' passed • checking '+name;
    await waitFor(predicate,name);
    passed.push(name);
  }
  const fits = () => w.innerWidth===width && w.document.documentElement.scrollWidth<=width;
  try {
    await verify('form',()=>get('#offer') && button('Check offer'));
    await verify('layout',fits);
    const image = new w.File([await (await fetch('/fixture')).blob()],'fee-request.png',{type:'image/png'});
    set('#offer','Company: Anthropic\nOfficial domain: example.com\nAct now!');
    set('#link','https://example.com/jobs');
    upload(image);
    await verify('upload',()=>has(image.name));
    upload(new w.File(['invalid'],'bad.txt',{type:'text/plain'}));
    await verify('invalid replacement',()=>has('No screenshot is attached') && !has(image.name));
    upload(image);
    await verify('retry',()=>has(image.name));
    if(width<820) {
      const menu = get('select[aria-label="Load an example"]');
      menu.value = [...menu.options].find(o=>o.text.includes('Published listing')).value;
      menu.dispatchEvent(new w.Event('change',{bubbles:true}));
    } else button('Published listing').click();
    await verify('example',()=>button('Restore draft'));
    button('Restore draft').click();
    await verify('restore',()=>has(image.name) && get('#link').value==='https://example.com/jobs');
    button('Check offer').click();
    await verify('verdict',()=>has('Payment requested') && has('Do not transfer money.'));
    await verify('OCR evidence',()=>get('.lead')?.innerText.includes('Pay a registration fee of INR 500.'));
    button('Score breakdown').click();
    await verify('probability',()=>has('High risk') && has('Estimated fraud probability') && has('balanced study sample'));
    button('Verification details and sources').click();
    await verify('offline state',()=>has('Unavailable'));
    await verify('result layout',fits);
    button('Edit offer').click();
    await verify('edit',()=>has(image.name) && get('#link')?.value==='https://example.com/jobs');
    get('#offer').dispatchEvent(new w.KeyboardEvent('keydown',{key:'Enter',ctrlKey:true,bubbles:true}));
    await verify('keyboard submission',()=>button('New check') && has('Payment requested'));
    button('New check').click();
    await verify('reset',()=>get('#offer')?.value==='' && get('#link')?.value==='' && has('Add screenshot'));
    item.textContent = width+'px PASS '+passed.length+' / '+passed.join(', ');
    frame.remove();
    return true;
  } catch(error) {
    item.textContent = width+'px FAIL after '+passed.length+' checks • '+error.message;
    return false;
  }
}
(async () => {
  let ok = true;
  for(const width of [390,1280]){
    const item=document.createElement('li');
    document.querySelector('ol').append(item);
    ok = (await exercise(width,item)) && ok;
  }
  document.title = document.querySelector('h1').innerText = ok?'Browser checks passed':'Browser checks failed';
})();
