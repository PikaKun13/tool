// YomiPop の VS Code 拡張機能：エディターの右クリックメニューに「YomiPop で読みを表示」を足す。
// 選んだ文字は、この PC で動いている YomiPop（127.0.0.1 だけで待ち受けている）に送るだけで、よそには出さない。
// 読みのポップアップは YomiPop が出す（マウスの位置に）。
// リモート接続（WSL・SSH）のときも、YomiPop のいる手元の PC で動くように extensionKind は "ui"。
"use strict";

const vscode = require("vscode");
const http = require("http");

const PORT = 48211;

function activate(context) {
  context.subscriptions.push(vscode.commands.registerTextEditorCommand("yomipop.read", (editor) => {
    const text = editor.selections
      .filter((selection) => !selection.isEmpty)
      .sort((a, b) => a.start.compareTo(b.start))
      .map((selection) => editor.document.getText(selection))
      .join("\n");
    if (text) send(text);
  }));
}

function send(text) {
  const body = new URLSearchParams({ text }).toString();
  const request = http.request({
    host: "127.0.0.1",
    port: PORT,
    path: "/read",
    method: "POST",
    timeout: 3000,
    headers: {
      "Content-Type": "application/x-www-form-urlencoded",
      "Content-Length": Buffer.byteLength(body),
      "X-YomiPop": "vscode",
    },
  }, (response) => {
    response.resume();
    if (response.statusCode !== 204) fail(`HTTP ${response.statusCode}`);
  });
  request.on("timeout", () => request.destroy(new Error("timeout")));
  request.on("error", (error) => fail(error.message));
  request.end(body);
}

function fail(detail) {
  vscode.window.showWarningMessage(`YomiPop に送れませんでした。YomiPop が起動しているか確かめてください。（${detail}）`);
}

module.exports = { activate };
