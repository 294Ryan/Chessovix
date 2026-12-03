<!---------------- LINKS_START -------------------->

[license]: https://github.com/294Ryan/Chessovix/blob/main/LICENSE
[readme]: https://github.com/294Ryan/Chessovix/blob/main/README.md
[trademark]: https://github.com/294Ryan/Chessovix/blob/main/TRADEMARK.md
[notices]: https://github.com/294Ryan/Chessovix/blob/main/THIRD_PARTY_NOTICES.md
[issues]: https://github.com/294Ryan/Chessovix/issues
[new_issue]: https://github.com/294Ryan/Chessovix/issues/new
[groq_console]: https://console.groq.com
[groq_keys]: https://console.groq.com/keys

<!----------------- LINKS_END --------------------->

<div id="top" align='center'>
  <h1><b>Development & Contribution Guide</b></h1>

  [Ways to Contribute](#ways-to-contribute) | [Setting Up](#setting-up) | [Architecture](#architecture) | [Coding Standards](#coding-standards) | [Testing](#testing) | [Building](#building-a-release) | [Pull Requests](#pull-requests)
</div>

Thank you for contributing to **Chessovix**. This guide covers how to report problems, set up a development environment, understand the code base, and submit changes.

---

## **Ways to Contribute**

- Report bugs with clear reproduction steps
- Propose features or optimizations (open an issue first)
- Improve documentation and guides
- Fix bugs, improve performance, or polish the UI
- Improve the AI Coach prompts in `assets/prompts/`
- Verify behavior on different Windows setups and report the results

---

## **Before You Start**

- Search the [issues][issues] for an existing report or proposal before opening a new one.
- Open an issue and wait for feedback before starting work on a new feature or a large change. Small fixes can go straight to a pull request.
- Keep each pull request focused on one change.
- Chessovix supports **Windows only** (the bundled Stockfish is a Windows x64 build) and has an **English-only** interface.
- Contributions are licensed under the project license, **GPL-3.0-or-later** (see [LICENSE][license]).
- Never commit API keys or other secrets.
- AI tools are allowed. See [Using AI Tools](#using-ai-tools).

---

## **Reporting Bugs**

[Open an issue][new_issue] and include:

| Item | Details |
| :-- | :-- |
| **Version** | Shown in **Settings → About** |
| **Windows version** | For example, Windows 11 23H2 (64-bit) |
| **Install type** | Installer, or run from source (with the Python version) |
| **Steps to reproduce** | The shortest sequence that triggers the problem |
| **Input** | The PGN, FEN, or chess.com link involved. Trim a long PGN to the smallest game that reproduces the issue. |
| **Expected / actual behavior** | What you expected and what happened |
| **Settings** | For analysis problems: analysis mode, Threads, Hash, MultiPV |
| **Screenshots or error text** | Use **Copy details** on error dialogs when it is offered |

> [!IMPORTANT]
> Remove your Groq API key from anything you post: screenshots, copied settings, and logs.

The installed app has no console window. To capture console output, run from source (see [Setting Up](#setting-up)) and copy what `python main.py` prints.

---

## **Suggesting Features**

Open an issue that describes the problem you want to solve before describing the solution. Include how you would use it, and any alternatives you considered. For classification changes, include example games or positions.

---

## **Setting Up**

### Requirements

| Name | Download or Installation |
| :-: | :--- |
| **Windows 10+ (64-bit)** | Required to run the app and the bundled Stockfish |
| **Python 3.13** | [python.org](https://www.python.org/downloads/windows/). Use an ASCII-only project path, which PyInstaller requires. |
| **Git** | [git-scm.com](https://git-scm.com/download/win) |
| **Python modules** | `pip install -r requirements.txt` (`pyqt5`, `python-chess`, `groq`) |
| **PyInstaller** (packaging only) | `pip install pyinstaller` |
| **Inno Setup 6** (installer only) | [jrsoftware.org](https://jrsoftware.org/isinfo.php) |

### Clone and run

```
git clone https://github.com/294Ryan/Chessovix.git
cd Chessovix
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python main.py
```

Run `python main.py` from the project root. Stockfish and the opening book are already in `engines/`, so no extra download is needed. Console output (including `[startup-preload]` warm-up warnings) appears in the terminal when running from source.

### App icon
`assets/icons/app_official.ico` is the official icon and is **not** tracked in Git. Without it, the app, PyInstaller, and Inno Setup fall back to `assets/icons/app_placeholder.ico`. Forks must not use the official icon (see [TRADEMARK.md][trademark]).

### AI Coach for development

The AI Coach uses the Groq API. A free key is enough for development.

1. Sign up or log in at [console.groq.com][groq_console].
2. Open [API Keys][groq_keys], click **Create API Key**, and copy the key (starts with `gsk_`). It is shown only once.
3. In the app, open **Settings → AI Coach**, paste the key, and click **Fetch** to load the models available to your key.
4. Select a text-generation (chat) model and click **OK**.

How the key is handled:

- The app reads the key only from its settings file: `%APPDATA%\Chessovix\settings.json` (key `coachApiKey`). There is no environment-variable lookup.
- The key is stored **in plain text**. That file is outside the repository, but treat it as a secret.
- `.gitignore` excludes `_settings.json` and `.my_api_key`. Use those names if you keep a local copy of a key or settings in the project folder, and check `git status` before every commit.
- Free-plan rate limits apply. When you test the Coach repeatedly, space out requests. A `429` error is shown in the app as `Rate limit reached`.

---

## **Technologies Used**

| Name | Description |
| :--: | :--- |
| **Python 3.13** | Language. Naming style is camelCase, with no type hints. |
| **PyQt5** | GUI toolkit (GPL-3.0). The board, chart, and result icons are drawn with `QPainter`. |
| **python-chess** | Rules, PGN and FEN handling, UCI engine control (`chess.engine.SimpleEngine`), Polyglot opening book (`chess.polyglot`). |
| **Stockfish 19** | Analysis engine and game opponent, bundled unmodified in `engines/`. Driven over UCI, with MultiPV and `UCI_Elo` for game strength. |
| **Perfect2023.bin** | Polyglot opening book, bundled unmodified in `engines/`. Used for the Book classification. |
| **Groq Python SDK** | AI Coach client (`chat.completions`, `models.list`). |
| **lichess chess-openings** | ECO opening names in `assets/eco/*.tsv` (CC0-1.0). |
| **Ubuntu Mono** | Application font in `assets/fonts/`. Missing glyphs fall back to Segoe UI Symbol. |
| **urllib + json** | chess.com game import. No third-party HTTP dependency. |
| **PyInstaller** | Packaging (onedir, no console window). |
| **Inno Setup 6** | Windows installer (`Chessovix.iss`). |

---

## **Project Structure**

```
Chessovix/
├── main.py                 # MainWindow, VarNode, workers, game engine, entry point
├── analyzer.py             # Stockfish analysis, classification, opening lookup
├── coach.py                # AI Coach prompts, Groq workers, error mapping
├── widgets.py              # Board, eval bar, chart, move list, panels, result modal
├── settings.py             # Settings dialog, defaults, validators, persistence
├── alert_dialog.py         # Alert / confirm dialogs and text viewer
├── popup_style.py          # Shared menu, combo popup, and tooltip styling
├── chesscom_loader.py      # chess.com link -> PGN
├── safe_thread.py          # SafeThread base class for all background threads
├── paths.py                # resourcePath() and userDataDir()
├── app_info.py             # Version, author, About-page content
├── packup.spec             # PyInstaller build configuration
├── Chessovix.iss           # Inno Setup installer script
├── requirements.txt
├── assets/
│   ├── eco/                # ECO opening tables (a.tsv ... e.tsv)
│   ├── fonts/              # Ubuntu Mono and its license files
│   ├── icons/              # Classification icons, menu icons, app icons
│   └── prompts/            # AI Coach prompt files (4)
├── engines/                # Stockfish, Perfect2023.bin, license and readme
├── images/                 # README banner and screenshots
├── LICENSE
├── TRADEMARK.md
├── THIRD_PARTY_NOTICES.md
├── README.md
├── CONTRIBUTING.md
└── .gitignore
```

Generated or local-only (ignored by Git): `.venv/`, `__pycache__/`, `build/`, `dist/`, `installer_output/`, `_settings.json`, `.my_api_key`, `_official_assets/`, `assets/icons/app_official.ico`, and local test scripts.

> [!IMPORTANT]
> This structure is provided for reference. Please refer to the current state of the repository for the actual layout.

---

## **Architecture**

### Modules

| Module | Responsibility |
| :-- | :-- |
| `main.py` | `MainWindow` (UI orchestration, mode switching, branch and game state), `VarNode` (variation tree), `LiveGameEngine`, and the background workers: `AnalysisWorker`, `VarAnalysisWorker`, `PositionAnalysisWorker`, `EngineMoveWorker`, `ChessComFetchWorker`, `StartupPreloadWorker`. |
| `analyzer.py` | `analyzeGame()`, win-rate conversion, `classifyMove()`, special classes (Brilliant, Great, Book), ECO loading, and the constants `STOCKFISH_PATH`, `BOOK_PATH`, `ANALYSIS_MODES`, `THRESHOLDS`, `POPEN_KWARGS`. |
| `coach.py` | Prompt construction, the five Coach workers, board-fact computation, and `_formatError()` (exception to user message). |
| `widgets.py` | `BoardWidget`, `EvalBarWidget`, `WinPChartWidget`, `MoveListWidget` / `MoveListPanel`, `MoveDetailWidget` (Analysis tab), `SummaryWidget`, `CoachReviewWidget`, `AiCoachWidget`, collapsible helpers, `GameOverModal`. |
| `settings.py` | `SettingsDialog`, `DEFAULT_SETTINGS`, `_settingValidators()`, load/save, `resolvePlayConfig()`. |
| `alert_dialog.py` / `popup_style.py` | Custom dialogs, and shared styling for menus, combo popups, and tooltips. |
| `safe_thread.py` | `SafeThread` and `waitAll()`. |
| `paths.py` | `resourcePath()` for read-only resources, `userDataDir()` for user data. |
| `app_info.py` | `APP_NAME`, `APP_VERSION`, `AUTHOR`, `GITHUB_URL`, `USER_AGENT`, and the data behind the About page. |

### Main flows

**Main-line analysis.** The input box accepts a PGN, FEN, or chess.com link. A link goes through `ChessComFetchWorker` to get a PGN. `startAnalysis()` validates the input and starts `AnalysisWorker`, which calls `analyzer.analyzeGame()`. That function opens Stockfish with `chess.engine.SimpleEngine.popen_uci(STOCKFISH_PATH, **POPEN_KWARGS)` and the Polyglot book, analyzes every position, and returns a list of per-move results (position FEN, SAN, classification, win-rate data, and `bestMoves`). `_onAnalysisFinished()` fills the widgets from that list.

**FEN root position.** A FEN becomes the root of the game. `PositionAnalysisWorker` analyzes that single position with the mode selected in the main window. FEN input is always validated by `_parseFenInput()` before it reaches the engine, because Stockfish 19 exits the process on illegal positions.

**Variations.** Dragging a piece or clicking an engine suggestion creates `VarNode` entries. `VarAnalysisWorker` analyzes them with the **Branch Mode** setting and uses the same special-class logic as the main line. Branches live in `MainWindow._branchRoots` and are cleared only when a new PGN or FEN is loaded.

**Game mode.** `LiveGameEngine` and `EngineMoveWorker` play Stockfish's moves. Strength comes from `resolvePlayConfig()` (Elo presets, Custom, or Max). A game extends the same `VarNode` tree, so finished games stay available as branches. PGN headers are attached to the game's nodes.

**AI Coach.** The UI builds a request, a `Coach*Worker` calls Groq off the UI thread, and the reply returns through a signal. Replies are bound to the position they were requested for (see [Maintenance rules](#maintenance-rules)).

### Threading

All background work runs in `QThread` subclasses that inherit **`SafeThread`**. `SafeThread` keeps every thread in a module-level list until it has really finished, so dropping the last Python reference to a worker cannot destroy a running thread (which aborts the whole program). Workers never touch widgets. They report back through signals. `closeEvent` calls `waitAll(1500)` and does not force-terminate threads.

### Paths and user data

| Function | Use |
| :-- | :-- |
| `resourcePath(*parts)` | Read-only resources: engine, book, ECO tables, icons, prompts, fonts, license files. Works from source and from PyInstaller (`sys._MEIPASS`). |
| `userDataDir()` | Read/write user data: `%APPDATA%\Chessovix`. Separate from the install folder and left in place by the uninstaller unless the user opts in. |

Never build resource paths from `__file__`. Never write to the folder `resourcePath()` points to.

### Settings

Settings are stored in `%APPDATA%\Chessovix\settings.json` and applied through `MainWindow._applySettings()`.

- `loadPersistedSettings()` validates every field with `_settingValidators()`. Invalid values reset to the default, missing fields are added, and removed fields are dropped. Any correction is written back immediately. A missing file is a first launch (nothing is written). A corrupt file is reset entirely.
- Validation is strict about types: `true` is not an integer, and `128.0` is not a valid `hash`.
- Saving writes a temporary file and then calls `os.replace()`, so an interrupted write cannot leave a truncated file.
- Renaming a key discards the old value (the new key gets its default). There is no migration.

| Key | Default | Valid values |
| :-- | :-- | :-- |
| `threads` | `1` | 1 to CPU core count |
| `hash` | `128` | 16, 64, 128, 256, 512 (MB) |
| `multipv` | `3` | 3 to 5 |
| `analysisMode` / `varAnalysisMode` | `"standard"` / `"fast"` | `fast`, `standard`, `deep`, `custom` |
| `customDepth` / `customMaxTime` | `null` | 1 to 40 plies / 1 to 60000 ms |
| `showBestArrow` / `showArrow` | `true` / `false` | boolean (blue / amber arrow) |
| `moveNotation` | `"san"` | `san`, `unicode` |
| `chartKeyClasses`, `winpLossClasses` | see `DEFAULT_SETTINGS` | lists of class names |
| `rightPanelFontScale` | `1.0` | 0.8 to 1.5 |
| `coachApiKey`, `coachModel` | `""` | strings |
| `coachLanguage` | `"English"` | a listed language, or free text via **Custom...** |
| `gameDifficulty` | `"intermediate"` | `intermediate`, `advanced`, `expert`, `master`, `genius`, `max`, `custom` |
| `gameCustomElo` / `gameCustomTime` | `null` | 1320 to 3190 / seconds (unset means 1.5 s) |
| `gameLiveAnalysis`, `gameShowArrow`, `gameShowBestArrow` | `false` | boolean |

### Analysis and classification

Win rate comes from the engine evaluation through a logistic model (`CP_GRADIENT` in `analyzer.py`). A move's class comes from its win-rate loss against the engine's best line:

| Class | Rule |
| :-- | :-- |
| Best / Excellent / Good | loss ≤ 0 / ≤ 0.02 / ≤ 0.05 |
| Inaccuracy / Mistake / Blunder | loss ≤ 0.10 / ≤ 0.20 / above 0.20 |
| Great | loss 0, and best move beats the second-best move by at least `GREAT_SECOND_GAP` (0.12) |
| Brilliant | all of the conditions below |
| Book | the move is in the Polyglot book (`Book (Transposition)` for transpositions) |

Priority is **Book > Brilliant > Great > the loss-based classes**. Thresholds live in `THRESHOLDS`.

**Brilliant** requires all of the following (`_classifySpecial()`):

1. Win-rate loss ≤ 0.02 (Best or Excellent)
2. Win rate after the move ≥ `BRILLIANT_MIN_POST` (0.45)
3. The move is not excluded: not a check evasion, not the only legal move, not a checkmating move (`_isExcludedFromBrilliant()`)
4. The move does not give up a forced mate the engine saw before the move (`_lostForcedMate()`)
5. The offered material is at least `BRILLIANT_MIN_SACRIFICE` (2) (`_offeredLoss()`)

The sacrifice test is a static exchange evaluation over the opponent's **legal** captures (`_cheapestLegalCapture()`, `_swapGain()`, `_bestSwapGain()`), minus the material the move itself captured. Piece values: pawn 1, knight and bishop 3, rook 5, queen 9, king 0. Do not reintroduce principal-variation-based sacrifice detection. It produced unstable results that varied with analysis mode, and it misclassified temporary sacrifices that win material back by force.

**Analysis modes** (`ANALYSIS_MODES`): Fast 0.2 s, Standard 0.5 s, Deep 1.0 s per position, and Custom (depth and/or time from Settings, whichever is reached first). With time-limited search, MultiPV lines can stop at different depths, so `_extractBestMoves()` sorts suggestions by win rate. Downstream code relies on `bestMoves[0]` being the highest win rate.

### AI Coach internals

| Component | Role |
| :-- | :-- |
| `assets/prompts/ai-coach-review-prompt.txt` | Overall review (`CoachReviewWorker`). The reply is parsed as JSON. |
| `assets/prompts/ai-coach-move-prompt.txt` | Single-move comment and follow-ups (`CoachMoveWorker`, `CoachFollowUpWorker`). |
| `assets/prompts/ai-coach-position-prompt.txt` | Root-position comment for FEN mode (`CoachPositionWorker`). |
| `assets/prompts/ai-coach-game-qa-prompt.txt` | Free-form questions about the whole game (`CoachGameQaWorker`). |
| `_formatError()` | Maps SDK exceptions to user messages. Also tells the UI whether the selected model should be removed from the available list. |

Design rules:

- Per-move comments receive **board facts** computed deterministically from the position (`_buildMoveFacts()`: what the move did, captures the opponent can win, mates in one, what was available before the move). Engine evaluations are never presented as facts. The prompt forbids justifying a move with "it is not the engine's choice" or "the win rate dropped".
- `_boardBeforeMove()` must fall back to the older prompt format on any failure. A comment must never fail because facts could not be built.
- Describe moves without arrow symbols. The prompts use `→` to mean "win rate before and after".
- Every `board.push()` needs a matching `pop()` in `try/finally`.
- If you change the class names, the fact markers (`[new: ...]`, `[already possible ...]`), or the data layout, update the matching prompt file in the same pull request.
- Each worker sets its own `max_tokens`. Models with a smaller context window fail with a message that `_formatError()` recognizes.

To add support for another provider, the Groq calls are in `coach.py` (workers) and `settings.py` (`_fetchModelsThread()`). Open an issue first, since it affects the settings schema, the AI Coach notice, and the privacy statement in the README.

### chess.com import

`chesscom_loader.py` runs two sequential steps: an unofficial callback (`https://www.chess.com/callback/{live|daily}/game/{id}`) returns the date and players, then the official Published-Data API (`https://api.chess.com/pub/player/{username}/games/{YYYY}/{MM}`) returns the month's games, and the game is matched by id. The `User-Agent` must be meaningful and include contact information, otherwise Cloudflare answers 403. It is built from `app_info.USER_AGENT`. Do not run the two steps concurrently, and do not hard-code the header. All failures raise `ChessComFetchError` with a message that is shown to the user as is.

### UI conventions

- Use `alert_dialog` (`alertWarning`, `alertError`, `alertInfo`, `alertConfirm`, `alertAction`, `showTextViewer`). Do not use `QMessageBox`. Button labels name the action (`Resign`, `Keep playing`), not Yes/No.
- Call `popup_style.styleMenu()` for every new `QMenu`. Tooltip styling lives only in `popup_style.TOOLTIP_QSS`.
- Palette: primary buttons blue `#2d5a8e`, danger actions red `#b8434a`, outline buttons `#555`. Do not add green primary buttons.
- Panel blocks use `_makeBlock()` and `_makeSectionTitle()`. Analysis-panel states go through `MoveDetailWidget._setState()`.
- The stylesheet must not set `font-family`, because it overrides the bundled font.

---

## **Coding Standards**

| Area | Convention |
| :-- | :-- |
| **Naming** | camelCase for functions and variables. No type hints. |
| **Comments** | English. Explain **why**: invariants, Qt or threading pitfalls, trade-offs, parameter and return shapes. Do not restate the code, and do not narrate bug-fix history. |
| **Block comments** | Full sentences ending with a period, wrapped at about 100 columns. |
| **Trailing comments** | Short phrases without a period. Move them above the line if the line exceeds about 110 columns. |
| **Section headers** | `### Title Case ###`, only inside long functions and classes. |
| **Docstrings** | First line is an imperative summary of at most 95 characters, ending with a period. Details follow after a blank line. For multi-line docstrings the closing `"""` is on its own line. |
| **User-visible text** | English, including console messages. The only exception is the native language names in `_LANGUAGES` (`settings.py`). |

### Maintenance rules

These come from bugs that were fixed once. Follow them when changing the related code.

**Threads and widgets**

| Rule | Reason |
| :-- | :-- |
| New background threads inherit `SafeThread`, never `QThread` directly. | Dropping the last reference to a running `QThread` aborts the program. |
| Call `hide()` before removing a widget with `setParent(None)` or `takeAt()`. | An unparented widget becomes a top-level window and flashes on screen. |
| Compute dynamic widget heights through the existing helpers: `_LabelCollapser` for wrapping text, `_CollapsibleBody` for fixed-height content. Their layouts use `setSpacing(0)`. | Wrapping labels inside `_CollapsibleBody` collapse to their minimum height. |

**Board and game state**

| Rule | Reason |
| :-- | :-- |
| Use `self._startBoard` as the start position. Do not write `chess.Board()` as move 0. | FEN and `[SetUp]` games would break. PGN export also reads it. |
| Create and enter variations only through `_enterVariation()` and `_enterSavedBranch()`. Mutate `_branchRoots` with `.clear()`, never reassign it. | `MoveListWidget` holds a reference to the same dict. |
| Call `_clearBranches()` only when a different game is loaded. | Leaving a variation must keep it. |
| Game PGN headers live on the nodes (`gameHeaders`, `gameSession`) and are read with `_currentGameHeaders()`. | A global flag would leak headers into unrelated PGNs. |
| In game mode, the start-position view (`_gameAtStart`) is a view state, not a node. Check it before refreshing from `_varCurrent`. Every exit path must reset it. | Stale results would overwrite the displayed position. |
| Entering a main-line screen explicitly calls `aiCoach.setVariationMode(False)`. | Do not rely on the previous screen exiting correctly. |
| While `BoardWidget._promo` is set, the board emits no moves. Anything that changes the position cancels it. | Prevents moves during promotion selection. |
| Termination reasons are lowercase phrases appended after `by `. | The result panel and the PGN `Termination` header share them. |

**Analysis and display**

| Rule | Reason |
| :-- | :-- |
| Build `bestMoves` only through `_extractBestMoves()`. | It sorts by win rate, and downstream code depends on that order. |
| Create arrows only through `_buildArrows()` and `_buildVarArrows()`. Call `_refreshBoardArrows()` after arrow settings change. | Each arrow carries a kind: blue `best`, amber `next`. |
| Never draw the amber arrow on the computer's turn in a game. | It would reveal the computer's next move. |
| Bind hover state to a position: `_hoverBestUci` with `_hoverKey`. Send an empty hover when engine rows are rebuilt. | Destroyed widgets never receive `leaveEvent`. |
| Use `_cheapestLegalCapture()` for "hanging" and "capturable" tests. Do not compare `board.attackers` counts. | Pinned pieces and illegal captures would count as attacks. |
| Wrap every `board.push()` in `try/finally` with `pop()`. | A failure would corrupt the caller's board. |
| `_classifySpecial()` has two call sites (`analyzeGame`, `VarAnalysisWorker`). Change both together, including how `mateBefore` and `mateIn` are passed. | They must classify identically. |
| Every `popen_uci()` call passes `**POPEN_KWARGS`. | Without `CREATE_NO_WINDOW`, a console window flashes per engine process. |
| Validate FEN before sending it to Stockfish. | Illegal positions make Stockfish 19 exit. |

**Classes and settings**

| Rule | Reason |
| :-- | :-- |
| When adding or removing a classification, update `analyzer.py` (rules and `summarizeResults`), `widgets.py` (`CLASSIFICATION_COLORS`, icon map, `SummaryWidget._CLS_ORDER`, weights), `settings.py` (`_CLS_ORDER`, `_WINP_CLS_ORDER`), and the four prompt files. | The class list is duplicated across modules. |
| Every key in `DEFAULT_SETTINGS` needs an entry in `_settingValidators()`. | A missing validator raises `KeyError` at startup. |
| Apply settings through `MainWindow._applySettings()`. | One path keeps the UI consistent. |
| Coach replies check `_coachTargetStillShown(node, idx)` before updating the panel, and the target is bound when the request is made. | The user may have moved to another move before the reply arrives. |

---

## **Testing**

The repository has no automated test suite yet. Test changes manually and describe what you checked in the pull request.

**Smoke test (run before submitting, and on a packaged build before a release)**

- The app starts without an error dialog.
- Paste a PGN and analyze it in at least two modes. The classification, Summary tab, and win-rate chart populate.
- Paste a FEN (including an invalid one) and confirm the position loads or the rejection reason is shown.
- Open and close **Settings** on every page, and confirm changes persist after restarting.
- Explore a variation by dragging a piece, leave it, and re-enter it from the Moves list badge.
- Start a game, play to the end (or resign), then use **Analyze game**.
- Paste a valid chess.com game link, then one with a nonexistent game id. The error message is in English.
- With a Groq key set: request a single-move comment, a follow-up, and the overall review. Without a key, confirm the rest of the app is unaffected.
- For UI changes, check different right-panel text sizes and a narrow window.

**Classification changes**

Compare results on a few well-known games before and after your change, in more than one analysis mode, and include the numbers of Brilliant, Great, Mistake, and Blunder moves in the pull request. Brilliant and Great depend on engine evaluation, so Fast mode can differ from Deep mode.

**AI Coach changes**

Test with at least two different models. Check moves with a clear mistake, a Brilliant move, and a quiet positional move. The comment should give a reason visible on the board and should not cite the engine as the reason.

---

## **Building a Release**

This section is for maintainers. Contributors normally do not need to build packages.

### Version
Change the version in **two places** and keep them identical:

- `APP_VERSION` in `app_info.py`
- `MyAppVersion` in `Chessovix.iss`

Never change `AppId` in `Chessovix.iss`. Inno Setup uses it to recognize an upgrade of the same program.

### Package with PyInstaller

Run from the project root, in an ASCII-only path, with the virtual environment active and PyInstaller installed:

```
pyinstaller --noconfirm --clean packup.spec
```

- `packup.spec` builds a onedir app with no console window. Output is `dist\Chessovix\Chessovix.exe`, with resources under `dist\Chessovix\_internal\`.
- The spec aborts with a list of missing files before building if a required file is absent (engine, opening book, prompts, ECO tables, font, license files).
- It uses `assets\icons\app_official.ico` when present and falls back to `assets\icons\app_placeholder.ico`.
- It bundles `assets/`, `engines/`, and the license files, and collects the whole `groq` package (`httpx`, `pydantic`, and other dependencies).
- UPX compression is off on purpose. It triggers antivirus false positives and the bundled engine should not be touched.
- Update `packup.spec` together with any change to bundled folders or required files.

Check the build:

- `_internal\engines\` contains Stockfish, `Perfect2023.bin`, and `Perfect2023-LICENSE.txt`.
- `_internal\assets\prompts\` contains the four prompt files.
- `_internal\assets\icons\` contains the four `menu_*.png` icons.
- The license files are in the `_internal` root (the About page reads them).
- Run `Chessovix.exe`, analyze a game, and open Settings.

### Build the installer

1. Install Inno Setup 6.
2. With `dist\Chessovix\` present in the project root, compile the script: open `Chessovix.iss` in the Inno Setup Compiler, or run `ISCC.exe Chessovix.iss`.
3. The output is `installer_output\Chessovix-<version>-Setup.exe`.

Installer behavior: per-user install without administrator rights, default path `%LOCALAPPDATA%\Programs\Chessovix`, license shown before install (no acceptance required), optional desktop shortcut (checked by default), English only, and a prompt on uninstall about deleting `%APPDATA%\Chessovix` (default No, and silent uninstalls always keep it).

### Release checklist

- [ ] Version updated in `app_info.py` and `Chessovix.iss`
- [ ] Fresh PyInstaller build and installer built
- [ ] Smoke test passed on the packaged build
- [ ] Install, upgrade, and uninstall tested, including the data-deletion prompt
- [ ] `THIRD_PARTY_NOTICES.md` and `app_info.THIRD_PARTY` match
- [ ] Release notes written, and the installer attached to the release

---

## **Using AI Tools**

Chessovix itself was developed and debugged with the help of AI tools, and you may use them when contributing. The rules are the same as for any other contribution:

- You are responsible for every line you submit. Read and understand the generated code, and be able to explain it during review.
- Test the change yourself. Run the [smoke test](#testing) and the checks for the area you changed. Generated code that was never run does not count as tested.
- Follow the [Coding Standards](#coding-standards) and [Maintenance rules](#maintenance-rules). Generated code often ignores project conventions, such as `SafeThread`, `alert_dialog`, and the settings validators.
- Check licensing. Do not submit output that reproduces code or assets you have no right to redistribute. Everything you submit must be compatible with the project license.
- Do not paste API keys, personal data, or other secrets into an AI tool.
- Keep pull requests small and focused. Large, unreviewed, machine-generated changes will be asked to be split or revised.

Disclosing that a change was AI-assisted is optional.

---

## **Third-Party Files and Licensing**

- The project is **GPL-3.0-or-later**, with additional terms under Section 7 (see [README][readme]). Dependencies (python-chess, PyQt5) are GPL, so the project cannot be relicensed as closed source.
- New dependencies and bundled files must have a license compatible with the GPL. Add them to [THIRD_PARTY_NOTICES.md][notices] **and** to `THIRD_PARTY` in `app_info.py` so the About page matches. Update `LICENSE_SCOPES` if the project's own scope changes.
- Do not add files you do not have the right to redistribute. Include the license text next to any bundled third-party file.
- `engines/Perfect2023.bin` is freeware for non-commercial distribution and may not be sold or modified. Do not change files in `engines/`. They are bundled unmodified.
- The name "Chessovix" and the official app icon are trademarks and are not covered by the GPL. Forks must use a different name and icon and must be clearly marked as modified. See [TRADEMARK.md][trademark].

---

## **Pull Requests**

1. Fork the repository and create a topic branch from `main`.
2. Make your change, following the [Coding Standards](#coding-standards) and [Maintenance rules](#maintenance-rules).
3. Run the [smoke test](#testing) and any checks specific to your change.
4. Review your own diff. Confirm there are no unrelated whole-file changes (for example, reformatting or line endings), no debug output, and no secrets.
5. Open a pull request against `main` and fill in the description.

**Pull request description**

- What changed and why, linked to the issue (for example, `Fixes #123`)
- How you tested it, including the Windows version
- Screenshots or a short recording for UI changes
- Any effect on settings, classification results, prompts, or licensing

**Checklist**

- [ ] The change is focused on one topic
- [ ] Comments and user-visible strings are in English and follow the standards
- [ ] New settings keys have defaults and validators
- [ ] Third-party additions are listed in `THIRD_PARTY_NOTICES.md` and `app_info.py`
- [ ] No API keys, personal data, or generated files are included
- [ ] Documentation is updated when behavior changes

Maintainers may ask for changes before merging. By submitting a pull request, you agree that your contribution is licensed under the project license.

---

## **Getting Help**

Open an [issue][issues] with your question. Include your Chessovix version and Windows version, and the steps you already tried.

---

## **Notes**
- Please comply with the terms of the license during development. See [LICENSE][license].
- Some necessary information is provided in the [README][readme]. Please refer to it for complete information.

<br>

<div align="center">
  <a href="#top">Back to top</a>
</div>