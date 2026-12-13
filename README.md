# 電機技師「錯題與計算拆解」Agent

兩個功能，共用同一個錯題庫：

1. **每日變形題生成器**：每天自動出 工程數學／電子學／電路學／工業配電／電力系統／電機機械 各 5 題計算題（共 30 題），附逐步推導、物理意義、常見陷阱、速算口訣，推播到 Email 與／或 LINE。
   - 每科預設 2 題是**你錯題庫裡的變形題**（優先挑重複出錯的標籤），其餘 3 題依考點輪替新出。
   - 每題要求模型附一行獨立算式 `check_expr`，由程式（AST 白名單，不會執行任意程式碼）重算並比對答案；不一致會自動請模型修正一次，仍不一致則在題目上標註 ⚠️。
2. **題庫自動分類與檢索**：錯題存成 Markdown（`mistakes/<科目>/<日期-id>.md`），自動產生 `INDEX.md`；每週彙整「高頻出題陷阱」與「速算口訣」到 `mistakes/TRAPS.md`。

## 快速開始

```bash
pip install -r requirements.txt
export ANTHROPIC_API_KEY=sk-ant-...        # 其他推播設定見 .env.example
python -m pytest -q                         # 離線測試（不需金鑰）

python -m pe_agent daily --no-send          # 生成今天 30 題 → out/YYYY-MM-DD.md
python -m pe_agent daily --subjects 電力系統 電機機械
python -m pe_agent daily                    # 生成並推播（有設定的管道才會送）
```

### 存錯題（AI 自動分類）

```bash
python -m pe_agent mistake add --auto \
  --question "某 20MVA、10% 發電機改用 100MVA 基準，標么值阻抗為何？" \
  --attempt "我直接算 10%×100/20 再乘電壓比"        # 正解可省略，AI 會補
# 長題目：--question-file q.txt --attempt-file mine.txt --solution-file ans.txt
```

AI 會判定科目、考點、標籤、錯誤類型（觀念／公式／計算／單位／粗心／題意）、陷阱、速算口訣。不想用 AI 就手動給 `--subject --topic --trap [--tags --error-type --shortcut]`。

### 檢索與彙整

```bash
python -m pe_agent mistake search 基準轉換
python -m pe_agent mistake search --subject 電機機械 --error-type 計算
python -m pe_agent digest              # AI 歸納高頻陷阱 → mistakes/TRAPS.md
python -m pe_agent digest --no-llm     # 只要本地統計
```

## 排程（GitHub Actions）

1. 把專案推到**私人** repo（錯題庫是你的學習資料）。
2. Settings → Secrets 加入：`ANTHROPIC_API_KEY`，以及 Email（`SMTP_HOST/PORT/USER/PASS`、`MAIL_TO`）或 LINE（`LINE_CHANNEL_TOKEN`、`LINE_TO`）。
3. `daily.yml` 每天台灣 06:30 出題並把 `out/` 存回 repo；`weekly-digest.yml` 每週日 21:00 彙整並推播。兩者都可在 Actions 頁手動觸發。

> 錯題要先 commit 進 repo，Actions 才讀得到（`git add mistakes && git commit && git push`）。

## 注意

- **LINE**：LINE Notify 已終止，改用 Messaging API push，需建立 channel 並取得自己的 userId。LINE 只推「題目」（避免超長），完整解答在 Email 與 `out/`。
- **AI 出題仍可能錯**：✅ 代表數值已被獨立算式驗算過；概念題標 ℹ️ 未驗算。正式考前的重要公式請對照教科書。
- 考點池與科目在 `pe_agent/config.py`，可自行增修；每科題數、變形題數用 `PE_QUESTIONS_PER_SUBJECT`、`PE_MISTAKE_VARIANTS` 調整。
