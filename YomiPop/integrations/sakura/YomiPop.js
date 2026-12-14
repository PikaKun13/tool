// サクラエディタのマクロ：選んだ文字を YomiPop に送り、読みをポップアップで出す（マウスの位置に）。
// 右クリックメニューへの登録のしかたは、YomiPop の README.md の「右クリックメニューから使う」を参照。
// 選んだ文字は、この PC で動いている YomiPop（127.0.0.1 だけで待ち受けている）に送るだけで、よそには出さない。
// このファイルは UTF-8（BOM 付き）で保存すること。BOM がないと、サクラエディタは Shift_JIS として読む。

var text = Editor.GetSelectedString(0);
if (text != "") {
    try {
        // ServerXMLHTTP（WinHTTP）は、ブラウザーのプロキシ設定を使わずに直接つなぐ
        var http = new ActiveXObject("MSXML2.ServerXMLHTTP.6.0");
        http.setTimeouts(1000, 1000, 3000, 3000);
        http.open("POST", "http://127.0.0.1:48211/read", false);
        http.setRequestHeader("Content-Type", "application/x-www-form-urlencoded");
        http.setRequestHeader("X-YomiPop", "sakura");
        http.send("text=" + encodeURIComponent(text));
        if (http.status != 204) {
            Editor.ErrorMsg("YomiPop に送れませんでした（HTTP " + http.status + "）。");
        }
    } catch (e) {
        Editor.ErrorMsg("YomiPop に送れませんでした。YomiPop が起動しているか確かめてください。\n" + e.message);
    }
}
