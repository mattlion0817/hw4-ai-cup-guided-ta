# AI CUP 引導助教 · HW4

這是供期末專題小組試用的 HW4 原版。助教使用本機 Qwen3-4B，協助學生檢查太陽能板瑕疵檢測與根因分析的做法。學生先寫下自己的想法，助教再根據競賽階段和問題，從知識庫找出相關規則，引導學生做下一個檢查。

## 先看一題

在「資料檢查」階段試試 [Q03](benchmark/cases.json)。

> **我目前的想法**　EO 和 IR 有同名檔案。我想用 EO 的框找對應 IR 模組，但我注意到兩種影像大小不同。
>
> **我的問題**　同名 EO 和 IR 可以直接複製多邊形座標，或者只依寬高等比例縮放嗎？我該先驗證什麼？

按「取得提示」後，先看助教引用了哪些資料。再補上自己的觀察，按「更多提示」逐步取得具體方法和短範例。按「新問題」會重設提示層級。另一種試閱方式是直接在 [HW4 原版回答](evidence/qwen_release.jsonl) 搜尋 `Q03`，查看當時的第一輪回覆與引用來源。

## 在 Windows 上執行

測試環境為 Windows 11 x64、Python 3.12 和 NVIDIA RTX 4060 Laptop GPU。在專案根目錄開啟 PowerShell，執行以下指令。第一次準備會下載約 2.5 GB 的 Qwen 模型與 llama.cpp，腳本會核對 SHA-256。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\setup_runtime.ps1
.\.venv\Scripts\python.exe .\launch.py
```

開啟 [本機助教](http://127.0.0.1:8765)。若要使用 CPU，請在啟動指令最後加上 `--cpu`。按 Ctrl+C 停止服務。網站和模型分別監聽本機的 8765 和 11435 埠。每段對話會存到 `logs/`，可在網頁下載 JSONL。

## 小組比較與重跑

[十題測試](benchmark/cases.json) 涵蓋任務理解、資料檢查、建模實驗、提交檢查和結果回顧，每個階段各兩題。這些題目依競賽經驗整理，於賽後重跑。對照新舊版時，可用題號比對相同的學生想法、問題和第一輪回覆。

助教啟動後，在專案根目錄另開 PowerShell。第一個指令測試輸出規則、三層提示、對話保存和重設。第二個指令重跑十題，每次執行請使用新的輸出檔名。

```powershell
.\.venv\Scripts\python.exe verify.py --out .runtime/verification
.\.venv\Scripts\python.exe benchmark/run_qwen.py --condition guided --output .runtime/guided-rerun.jsonl
```

## 程式結構與目前限制

- [launch.py](launch.py) 啟動模型和網頁。[app.py](app.py) 管理 FastAPI 路由與對話狀態，[web/](web/) 提供操作介面。
- [tutor.py](tutor.py) 從 [knowledge.json](knowledge.json) 檢索資料，套用 [prompts.py](prompts.py) 的提示指令，檢查模型輸出並記錄對話。
- 目前由學生按「更多提示」逐層取得方向、具體方法和最多十行的短範例。程式依程式碼行數、函式或類別定義和部分任務規則檢查回覆。自動判斷學生是否卡住、辨認針對該題的完整解答，都是後續可改善的地方。

競賽知識取自 [AIdea 官方議題](https://www.aidea-web.tw/topic/3c8ec48b-0dff-4b14-9b5e-d91bbb98c699?lang=zh)、評測工具與資料集補充說明。推論使用 [Qwen3-4B-Instruct-2507 Q4_K_M](https://huggingface.co/unsloth/Qwen3-4B-Instruct-2507-GGUF/tree/a06e946bb6b655725eafa393f4a9745d460374c9) 和 [llama.cpp b13304](https://github.com/ggml-org/llama.cpp/releases/tag/b13304)。
