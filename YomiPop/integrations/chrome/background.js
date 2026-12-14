// YomiPop の Chrome 拡張機能：文字を選んで右クリックしたときのメニューに「YomiPop で読みを表示」を足す。
// 選んだ文字は、この PC で動いている YomiPop（127.0.0.1 だけで待ち受けている）に送るだけで、よそには出さない。
// 読みのポップアップは YomiPop が出す（マウスの位置に）。

const ENDPOINT = "http://127.0.0.1:48211/read";
const MENU_ID = "yomipop-read";

chrome.runtime.onInstalled.addListener(() => {
  chrome.contextMenus.create({ id: MENU_ID, title: "YomiPop で読みを表示", contexts: ["selection"] });
});

chrome.contextMenus.onClicked.addListener(async (info) => {
  if (info.menuItemId !== MENU_ID || !info.selectionText) return;
  try {
    const response = await fetch(ENDPOINT, {
      method: "POST",
      headers: { "X-YomiPop": "chrome" },
      body: new URLSearchParams({ text: info.selectionText }),
      signal: AbortSignal.timeout(3000),
    });
    if (response.status !== 204) throw new Error(`HTTP ${response.status}`);
  } catch (error) {
    chrome.notifications.create({
      type: "basic",
      iconUrl: "icon128.png",
      title: "YomiPop",
      message: `YomiPop に送れませんでした。YomiPop が起動しているか確かめてください。（${error.message}）`,
    });
  }
});
