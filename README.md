<!---------------- LINKS_START -------------------->

[release_badge]: https://img.shields.io/github/release/294Ryan/Chessovix?color=red&label=Release&style=flat-square
[star_badge]: https://img.shields.io/endpoint?color=yellow&url=https://api.pinstudios.net/api/badges/stars/294Ryan/Chessovix&style=flat-square
[license_badge]: https://img.shields.io/badge/License-GPL--3.0--or--later-orange?color=orange&style=flat-square
[os_badge]: https://img.shields.io/badge/Supported-Windows_10+_x64-blue?style=flat-square
[contributors_badge]: https://contrib.rocks/image?repo=294Ryan/Chessovix

[last_release]: https://github.com/294Ryan/Chessovix/releases/latest
[release]: https://github.com/294Ryan/Chessovix/releases
[star]: https://github.com/294Ryan/Chessovix/stargazers
[license]: https://github.com/294Ryan/Chessovix/blob/main/LICENSE
[contributors]: https://github.com/294Ryan/Chessovix/graphs/contributors
[issues]: https://github.com/294Ryan/Chessovix/issues
[contributing]: https://github.com/294Ryan/Chessovix/blob/main/CONTRIBUTING.md
[trademark]: https://github.com/294Ryan/Chessovix/blob/main/TRADEMARK.md
[notices]: https://github.com/294Ryan/Chessovix/blob/main/THIRD_PARTY_NOTICES.md
[groq_console]: https://console.groq.com
[groq_keys]: https://console.groq.com/keys

<!----------------- LINKS_END --------------------->

<div align='center'>
  <img id="top" src='images/banner.png' width='640' alt='Chessovix'>
  <br>
  <h3>A local Stockfish-powered chess game analyzer with AI coaching</h3>

  ![Python](https://img.shields.io/badge/python-%233670A0.svg?style=for-the-badge&logo=python&logoColor=ffdd54)
  ![PyQt5](https://img.shields.io/badge/PyQt5-%2341CD52.svg?style=for-the-badge&logo=qt&logoColor=white)
  <br>

  [![Release][release_badge]][last_release]
  [![Stars][star_badge]][star]
  [![License][license_badge]][license]
  ![Supported OS][os_badge]
  <br>

  [Quick Start](#quick-start) | [Usage](#usage) | [Features](#features) | [Screenshots](#screenshots) | [AI Coach Setup](#ai-coach-setup) | [FAQ](#faq) | [License](#license) | [Contributing](#contributing) | [Contributors](#contributors)

  <br>
  <img src='images/screenshots/board_analyze.png' width='820' alt='Chessovix analysis view'>

</div>

---

## **Quick Start**

> [!NOTE]
> System Requirements:  
> Windows 10 or above (64-bit)  
> Python 3.13 (required only when running from source)  
> Internet connection (required only for the AI Coach and chess.com game links)  

- **Direct Download (Recommended)**: Go to [Release][release], download `Chessovix-1.0.0-Setup.exe`, and run it.
  - Installs for the current user only. No administrator rights are needed.
  - Default location: `%LOCALAPPDATA%\Programs\Chessovix`.
  - The desktop shortcut is optional (checked by default). The Start menu shortcut is always created.
  - On uninstall, you are asked whether to also delete your settings in `%APPDATA%\Chessovix` (default: No).
- **Run from Source**: Stockfish and the opening book are already in `engines/`, so no extra download is needed.
  ```
  git clone https://github.com/294Ryan/Chessovix.git
  cd Chessovix
  python -m venv .venv
  .venv\Scripts\activate
  pip install -r requirements.txt
  python main.py
  ```

---

## **Usage**

### Analyze a game

1. Paste a **PGN**, a **FEN**, or a **chess.com game link** into the input box on the **PGN / FEN** tab.
2. Press **Analyze**. Use the **▾** next to the button to choose the analysis mode.
3. When the analysis finishes, step through the game and read the results in the **Analysis**, **Coach**, and **Summary** tabs on the right.

| Input | Accepted forms |
| :-- | :-- |
| **PGN** | Standard PGN text. Games with a `[SetUp "1"]` / `[FEN]` header start from that position. |
| **FEN** | A single position. It becomes the root position: you can analyze it and play on from it. |
| **chess.com link** | `https://www.chess.com/game/live/<id>`, `https://www.chess.com/game/daily/<id>`, or `https://www.chess.com/analysis/game/live/<id>`. Finished games only. |

| Mode | Engine limit | Use it for |
| :-: | :-- | :-- |
| **Fast** | 0.2 s per position | Quick look at a long game |
| **Standard** (default) | 0.5 s per position | General use |
| **Deep** | 1.0 s per position | Careful review |
| **Custom** | Depth and/or max time from **Settings → Analysis Modes** | Full control. Set at least one limit; the engine stops at whichever is reached first. |

### Controls

| Action | How |
| :-- | :-- |
| Step through moves | **←** / **→**, or click a move in the Moves list |
| Auto-play the game | **Play** button |
| Explore a variation | Drag a piece on the board. The new move is analyzed with the **Branch Mode** engine setting. |
| Preview or open an engine suggestion | Hover a row in **Engine suggestions** to preview it on the board. Click it to branch from the position before the move. |
| Return from a variation | **Esc**, or **←** on the first move of the variation |
| Copy the current line | **PGN** / **FEN** buttons |
| Flip the board | **Flip Board** |
| Play against Stockfish | **game** button (details below) |

### Play against Stockfish

The **game** button starts a game from the position currently on the board. You play the side at the bottom of the board, so flip the board first to play Black.

- Difficulty presets: **Intermediate** (1350), **Advanced** (1700), **Expert** (2000), **Master** (2500), **Genius** (3000), **Max** (full strength), and **Custom** (Elo 1320–3190 and think time). Configure them in **Settings → Game**.
- Optional live analysis and arrows during the game (off by default).
- When the game ends, a result panel offers **Analyze game**, **Copy PGN**, and **Exit game**. **Esc** acts as **Exit game** while a game is running.

---

## **Features**

| Feature | Description |
| :-- | :-- |
| **Local engine analysis** | Bundled **Stockfish 19** runs on your machine. Three engine suggestions per position by default (MultiPV 3–5 in Settings). |
| **Move classification** | Nine classes with win-rate-based thresholds. See [Move classification](#move-classification). |
| **Game summary** | Accuracy, estimated Elo, classification counts, and performance rating for the whole game and for the opening, middlegame, and endgame. |
| **Visual feedback** | Evaluation bar, win-rate chart with markers on key moves, opening names (ECO), blue and amber arrows, check and checkmate effects. |
| **Variations** | Explore any line by dragging pieces. Variations are analyzed live, kept for the session, and marked with badges in the Moves list. |
| **Custom positions** | Load any FEN. Positions are validated before they reach the engine. |
| **AI Coach** | Optional. Overall game review, per-move comments with follow-up questions, and free-form questions about the game. See [AI Coach Setup](#ai-coach-setup). |
| **Play vs Stockfish** | Six difficulty presets plus a custom Elo and think-time mode, with optional live analysis and a post-game result panel. |
| **chess.com import** | Paste a game link instead of a PGN. |
| **Customization** | SAN or Unicode move notation, right-panel text size (80%–150%), selectable chart markers and win-rate-change columns, Threads / Hash / MultiPV. |

### Move classification

| Icon | Class | Rule |
| :-: | :-- | :-- |
| <img src="assets/icons/brilliant.png" width="28" alt="Brilliant"> | **Brilliant** | Win-rate loss ≤ 2%, win rate after the move ≥ 45%, and a net material sacrifice of at least 2 points (minor piece for a pawn, or exchange sacrifice, or more). Forced moves, check evasions, checkmating moves, and moves that give up a forced mate are excluded. |
| <img src="assets/icons/great.png" width="28" alt="Great"> | **Great** | The best move, and at least 12 percentage points better than the engine's second choice. |
| <img src="assets/icons/book.png" width="28" alt="Book"> | **Book** | Found in the bundled opening book (transpositions included). |
| <img src="assets/icons/best.png" width="28" alt="Best"> | **Best** | Win-rate loss of 0%. |
| <img src="assets/icons/excellent.png" width="28" alt="Excellent"> | **Excellent** | Win-rate loss ≤ 2%. |
| <img src="assets/icons/good.png" width="28" alt="Good"> | **Good** | Win-rate loss ≤ 5%. |
| <img src="assets/icons/inaccuracy.png" width="28" alt="Inaccuracy"> | **Inaccuracy** | Win-rate loss ≤ 10%. |
| <img src="assets/icons/mistake.png" width="28" alt="Mistake"> | **Mistake** | Win-rate loss ≤ 20%. |
| <img src="assets/icons/blunder.png" width="28" alt="Blunder"> | **Blunder** | Win-rate loss above 20%. |

Win rates are derived from the engine evaluation. Brilliant and Great depend on engine results, so the same move can be classified differently in different analysis modes.

---

## **Screenshots**

### Main window

<table>
  <tr>
    <th align="center">Analysis view</th>
  </tr>
  <tr>
    <td align="center"><a href="images/screenshots/board_analyze.png"><img src="images/screenshots/board_analyze.png" width="800" alt="Analysis view"></a></td>
  </tr>
  <tr>
    <th align="center">Game view (playing against Stockfish)</th>
  </tr>
  <tr>
    <td align="center"><a href="images/screenshots/board_game.png"><img src="images/screenshots/board_game.png" width="800" alt="Game view"></a></td>
  </tr>
</table>

### Right panel tabs

<table>
  <tr>
    <th align="center" width="33%">Analysis</th>
    <th align="center" width="33%">Coach</th>
    <th align="center" width="33%">Summary</th>
  </tr>
  <tr>
    <td align="center"><a href="images/screenshots/tab_analysis.png"><img src="images/screenshots/tab_analysis.png" width="100%" alt="Analysis tab"></a></td>
    <td align="center"><a href="images/screenshots/tab_coach.png"><img src="images/screenshots/tab_coach.png" width="100%" alt="Coach tab"></a></td>
    <td align="center"><a href="images/screenshots/tab_summary.png"><img src="images/screenshots/tab_summary.png" width="100%" alt="Summary tab"></a></td>
  </tr>
  <tr>
    <td align="center">Engine suggestions, move class, and AI Coach comment for the selected move</td>
    <td align="center">Overall, opening, middlegame, and endgame review, plus a Q&amp;A box</td>
    <td align="center">Accuracy, estimated Elo, class counts, and performance rating</td>
  </tr>
</table>

### Settings

<details>
<summary><b>Show all settings pages</b></summary>
<br>

<table>
  <tr>
    <th align="center" width="50%">Stockfish</th>
    <th align="center" width="50%">Analysis Modes</th>
  </tr>
  <tr>
    <td align="center"><a href="images/screenshots/settings_stockfish.png"><img src="images/screenshots/settings_stockfish.png" width="100%" alt="Stockfish settings"></a></td>
    <td align="center"><a href="images/screenshots/settings_analysismode.png"><img src="images/screenshots/settings_analysismode.png" width="100%" alt="Analysis Modes settings"></a></td>
  </tr>
  <tr>
    <td align="center">Threads, hash size, MultiPV</td>
    <td align="center">Branch mode and Custom mode limits</td>
  </tr>
  <tr>
    <th align="center">Board / Display</th>
    <th align="center">AI Coach</th>
  </tr>
  <tr>
    <td align="center"><a href="images/screenshots/settings_boarddisplay.png"><img src="images/screenshots/settings_boarddisplay.png" width="100%" alt="Board / Display settings"></a></td>
    <td align="center"><a href="images/screenshots/settings_aicoach.png"><img src="images/screenshots/settings_aicoach.png" width="100%" alt="AI Coach settings"></a></td>
  </tr>
  <tr>
    <td align="center">Arrows, notation, text size, chart markers</td>
    <td align="center">API key, model, reply language</td>
  </tr>
  <tr>
    <th align="center">Game</th>
    <th></th>
  </tr>
  <tr>
    <td align="center"><a href="images/screenshots/settings_game.png"><img src="images/screenshots/settings_game.png" width="100%" alt="Game settings"></a></td>
    <td></td>
  </tr>
  <tr>
    <td align="center">Difficulty, live analysis, arrows</td>
    <td></td>
  </tr>
</table>

</details>

---

## **AI Coach Setup**

The AI Coach is optional. Without it, every other feature works offline. It uses the [Groq][groq_console] API, and you supply your own API key.

### Get a Groq API key

1. Sign up or log in at [console.groq.com][groq_console].
2. Open the [API Keys][groq_keys] page and click **Create API Key**.
3. Name the key and confirm.
4. Copy the key (it starts with `gsk_`) right away. Groq shows it only once. If you lose it, delete it and create a new one.

Free-plan limits (requests per minute, tokens per day) depend on the model and can change. The Limits page in the Groq console shows what applies to your account.

### Connect it to Chessovix

1. Open **Settings → AI Coach**.
2. Paste the key into **API Key**.
3. Click **Fetch**. The **Model** field becomes a list of the models your key can use. Pick a text-generation (chat) model. If you already know the model ID, you can type it into the **Model** field instead.
4. Optionally set **Reply Language**: English, 繁體中文, 簡體中文, 日本語, 한국어, Español, Français, Deutsch, or any language you type under **Custom...**.
5. Click **OK**.

After the next analysis, an **AI Coach** block appears under **Engine suggestions** in the Analysis tab (comment for the selected move, with an **Ask about this move...** box). The Coach tab holds the overall game review and the **Ask about this game** box.

> [!WARNING]
> The AI Coach sends game data to Groq: moves, per-move classifications and win rates, engine suggestions, and your questions. You must comply with Groq's terms of service.  
> Your API key is stored **in plain text** in `%APPDATA%\Chessovix\settings.json`. Do not share that file, and do not paste the key into issues or screenshots.  
> Generated comments can be wrong. Treat them as commentary, not as engine output.

### Troubleshooting

| Message | What to do |
| :-- | :-- |
| `Invalid API Key` | Re-enter the key in **Settings → AI Coach**. Check for extra spaces, or create a new key in the Groq console. |
| `Rate limit reached` | Wait the time shown and retry. Your Groq account limits apply. |
| `Network error` | Check your internet connection. |
| `This model does not support chat completions` / `...chat format` / `...returned an empty response` / `...token limit is too small` | Pick a different text-generation model in **Settings → AI Coach**. |
| `This model requires terms acceptance on Groq Console` | Open the link in the message, accept the terms on Groq, then retry. Or select a different model. |
| `The AI returned an unexpected format` | Retry. If it keeps happening, switch models. |

---

## **FAQ**

<details>
<summary><b>Does it run on macOS or Linux?</b></summary>
<br>
No. The bundled Stockfish is a Windows x64 executable, and the app is built and tested for Windows only.
</details>

<details>
<summary><b>Does analysis need an internet connection?</b></summary>
<br>
No. Analysis, the opening book, and games against Stockfish run locally. The network is used only for chess.com game links and the AI Coach.
</details>

<details>
<summary><b>Do I need an API key?</b></summary>
<br>
Only for the AI Coach. See <a href="#ai-coach-setup">AI Coach Setup</a>.
</details>

<details>
<summary><b>Can I use an AI provider other than Groq?</b></summary>
<br>
Not in v1.0.0. The AI Coach talks to Groq only.
</details>

<details>
<summary><b>Where are my settings stored?</b></summary>
<br>
In <code>%APPDATA%\Chessovix\settings.json</code>. It is kept when you update, and the uninstaller asks before deleting it. The API key inside is not encrypted.
</details>

<details>
<summary><b>Are my variations saved?</b></summary>
<br>
Variations stay in memory. They survive leaving a variation, but they are cleared when you load another PGN or FEN, and lost when you close the app. Use <b>PGN</b> to copy the current line.
</details>

<details>
<summary><b>A chess.com link fails to load.</b></summary>
<br>
Only finished games can be fetched. The link import relies on an unofficial chess.com endpoint that may change or be blocked. If it fails, copy the PGN from chess.com and paste it instead.
</details>

<details>
<summary><b>Why do the results differ from Chess.com Game Review?</b></summary>
<br>
Chessovix is inspired by Chess.com's review but is an independent implementation. Accuracy and estimated Elo are calibrated from community research, not an official formula, and the Book class covers fewer positions. Brilliant and Great depend on engine results, so they can also change between analysis modes.
</details>

<details>
<summary><b>Why can't I set a game Elo below 1320?</b></summary>
<br>
Stockfish 19 limits <code>UCI_Elo</code> to 1320–3190. The game presets start at 1350. Elo values written to the game PGN are the configured values, and <b>Max</b> mode writes <code>?</code>.
</details>

<details>
<summary><b>"Stockfish not found" appears, or analysis fails immediately.</b></summary>
<br>
The app expects <code>engines\stockfish-windows-x86-64-universal.exe</code> and <code>engines\Perfect2023.bin</code>. The opening book is required for analysis. Reinstall, or restore both files when running from source.
</details>

<details>
<summary><b>Can I use my own Stockfish build?</b></summary>
<br>
You can replace the files in <code>engines\</code> with your own copies <b>using the same file names</b> (see <a href="engines/README.md">engines/README.md</a>). For an installed copy the folder is <code>%LOCALAPPDATA%\Programs\Chessovix\_internal\engines</code>. Behavior with other Stockfish versions is not guaranteed.
</details>

<details>
<summary><b>Can I redistribute or sell Chessovix?</b></summary>
<br>
See <a href="#license">License</a>. The GPL allows redistribution under the same license, but the bundled <code>Perfect2023.bin</code> may not be sold, and the name and official icon are not licensed for forks.
</details>

---

## **License**
License: [GPL-3.0-or-later][license]  
Copyright (C) 2026 294Ryan

> [!WARNING]
> Please use the contents of this project within the scope permitted by the license. Users are solely responsible for any consequences resulting from improper or negligent use.

Code, prompts, and original icons are covered by the GPL. Additional terms under GPL-3.0 Section 7 apply:

- **(7e)** No rights are granted to use the name "Chessovix" or the official app icon as trademarks. See [TRADEMARK.md][trademark].
- **(7c)** Modified versions must be marked as such and must not be misrepresented as the original. Forks must use a different name and a different application icon.

| Scope | License |
| :-- | :-- |
| Application source code (`*.py`) | GPL-3.0-or-later |
| AI Coach prompts (`assets/prompts/`) | GPL-3.0-or-later |
| Icons (`assets/icons/`, original artwork) | GPL-3.0-or-later (the official app icon is excluded) |
| Stockfish 19 (`engines/`, bundled unmodified) | GPL-3.0 |
| `Perfect2023.bin` (`engines/`, bundled unmodified) | Freeware: free non-commercial distribution only, **may not be sold**. Not covered by this project's GPL grant. |
| Product name and official app icon | Trademark. No rights granted by the GPL. |

Other bundled components (python-chess, PyQt5, Groq Python SDK, lichess chess-openings, Ubuntu Mono) and their licenses are listed in [THIRD_PARTY_NOTICES.md][notices].

---

## **AI-Assisted Development**
This project was developed and debugged with the help of AI tools. All code is reviewed and tested by the maintainer before release. Contributors are free to use AI tools as well. See the [Contributing Guide][contributing] for expectations.

---

## **Contributing**
Report bugs, propose features, or submit pull requests. Read the [Development & Contribution Guide][contributing] first. For questions and bug reports, open an [issue][issues].

---

## **Contributors**
[![Contributors][contributors_badge]][contributors]

<br><br>
<div align="center">
  <a href="#top">Back to top</a>
</div>