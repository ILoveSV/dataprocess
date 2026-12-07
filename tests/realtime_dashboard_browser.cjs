/* Optional end-to-end test: NODE_PATH must point to the bundled Playwright. */
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const path = require("node:path");
const root = process.env.DASHBOARD_URL || "http://127.0.0.1:8765";
const out = process.env.DASHBOARD_SCREENSHOTS || "tmp";

(async()=>{
  const browser=await chromium.launch({channel:"chrome",headless:true});
  try{
    const page=await browser.newPage({viewport:{width:1440,height:1100},acceptDownloads:true});
    const issues=[];
    page.on("pageerror",e=>issues.push(e.message));
    await page.goto(root);
    await page.getByRole("heading",{name:"阵列信号监测台"}).waitFor();
    await page.locator("#configure").click();
    await page.getByRole("button",{name:"浏览采集文件"}).click();
    await page.locator("#fileList button").first().waitFor();
    await page.locator("#closePicker").click();
    await page.getByRole("button",{name:"海试样件 · 3 m"}).click();
    await page.getByRole("button",{name:"开始回放"}).click();
    await page.waitForFunction(()=>parseFloat(document.querySelector("#clock").innerText)>=1.2,{},{timeout:90000});
    await page.locator("#play").click();
    await page.waitForFunction(()=>document.querySelector("#topStatus").innerText==="已暂停");
    const t=await page.locator("#clock").innerText();
    await page.locator("#step").click();
    await page.waitForFunction(x=>document.querySelector("#clock").innerText!==x,t);
    const t1=await page.locator("#clock").innerText();
    assert.ok(Math.abs(parseFloat(t1)-parseFloat(t)-.1)<1e-6,[t,t1]);
    await page.waitForTimeout(650);
    assert.equal(await page.locator("#clock").innerText(),t1);
    await page.locator("#speed").selectOption("4");
    await page.locator("#play").click();
    await page.waitForFunction(()=>document.querySelector("#response").innerText.includes("脉冲")||
                                   document.querySelector("#responseInfo").innerText.includes("脉冲"),{},{timeout:90000});
    await page.locator("#play").click();
    await page.waitForFunction(()=>document.querySelector("#topStatus").innerText==="已暂停");
    await page.locator("#channel").selectOption("5");
    await page.getByRole("button",{name:"频带 RMS"}).click();
    assert.equal(await page.locator(".bandTools select:visible").count(),4);
    assert.equal(await page.locator(".timelineRow:not(.timelineAxis):visible").count(),5);
    assert.equal(await page.locator("#channels tr").count(),12);
    await page.waitForFunction(()=>document.querySelector("#events").innerText.includes("同步"),{},{timeout:20000});
    assert.equal(await page.locator(".chartGrid .chartPane:visible").count(),4);
    await page.locator("#channel2").selectOption("7");
    assert.equal(await page.locator("#channel2").inputValue(),"7");
    const drawn=await page.locator(".chartGrid .chartPane:visible > .chartWrap canvas").evaluateAll(cs=>cs.map(c=>{
      const d=c.getContext("2d").getImageData(0,0,c.width,c.height).data;
      let marks=0;for(let i=0;i<d.length;i+=4)if(d[i]<30&&d[i+1]>85&&d[i+1]<150&&d[i+3]>90)marks++;
      return marks;
    }));
    assert.ok(drawn.every(count=>count>10),drawn);
    const [download]=await Promise.all([page.waitForEvent("download"),page.locator("#export").click()]);
    assert.equal(download.suggestedFilename(),"response-events.csv");
    await page.screenshot({path:path.join(out,"realtime_monitor_desktop.png"),fullPage:true});
    await page.setViewportSize({width:390,height:844});
    assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth),390);
    await page.screenshot({path:path.join(out,"realtime_monitor_mobile.png"),fullPage:true});
    await page.locator("#stop").click();
    await page.waitForFunction(()=>document.querySelector("#topStatus").innerText==="已停止");
    await page.locator("#speed").selectOption("16");
    await page.locator("#configure").click();
    await page.getByRole("button",{name:"水泵 · TC2 / 4 m"}).click();
    await page.getByRole("button",{name:"开始回放"}).click();
    await page.waitForFunction(()=>document.querySelector("#response").innerText.includes("运行候选")&&
                                   document.querySelector("#linePump").title.includes("阈值"),{},{timeout:90000});
    assert.match(await page.locator("#refInfo").innerText(),/10\.0 s/);
    await page.locator("#stop").click();
    await page.waitForFunction(()=>["已停止","回放完成"].includes(document.querySelector("#topStatus").innerText));
    await page.locator("#configure").click();
    await page.getByRole("button",{name:"海试样件 · 3 m"}).click();
    await page.locator("#mode").selectOption("none");
    await page.getByRole("button",{name:"开始回放"}).click();
    await page.waitForFunction(()=>document.querySelector("#fileName").innerText.startsWith("20261130170252")&&
                                    parseFloat(document.querySelector("#clock").innerText)>=1.1,{},{timeout:30000});
    assert.equal(await page.locator("#bgState").innerText(),"未标定");
    assert.equal(await page.locator("#response").innerText(),"未评估");
    assert.notEqual(await page.locator("#channels tr").first().locator("td").nth(1).innerText(),"—");
    await page.locator("#stop").click();
    await page.waitForFunction(()=>["已停止","回放完成"].includes(document.querySelector("#topStatus").innerText));
    assert.deepEqual(issues,[]);
    console.log("Real sea and pump files, picker, calibrated replay, pause/step, pulse, charts, export and mobile layout passed.");
  }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
