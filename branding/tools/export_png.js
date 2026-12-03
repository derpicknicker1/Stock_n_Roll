const { chromium } = require('playwright'); const fs=require('fs');
const jobs = JSON.parse(fs.readFileSync(process.argv[2],'utf8'));
(async () => {
  const b = await chromium.launch(); const p = await b.newPage();
  for (const [svgFile, png, w, h] of jobs) {
    await p.setViewportSize({width:w, height:h});
    const svg = fs.readFileSync(svgFile);
    await p.setContent(`<html><body style="margin:0;background:transparent"><img id=i src="data:image/svg+xml;base64,${svg.toString('base64')}" style="width:${w}px;height:${h}px;display:block"></body></html>`);
    await p.waitForFunction(() => document.getElementById('i').complete);
    await p.screenshot({path: png, omitBackground: true, clip:{x:0,y:0,width:w,height:h}});
  }
  await b.close();
})();
