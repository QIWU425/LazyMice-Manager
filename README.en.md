# LazyMice-Manager

**[Download the Windows x64 portable ZIP](https://github.com/QIWU425/LazyMice-Manager/releases/download/v2.1.0/LazyMice-Manager-2.1.0-Windows-x64.zip)** · [First launch](#portable) · [SHA-256](https://github.com/QIWU425/LazyMice-Manager/releases/download/v2.1.0/LazyMice-Manager-2.1.0-Windows-x64.zip.sha256) · [简体中文](README.md)

On Windows 10 or 11 x64, right-click the ZIP, choose **Extract All**, then double-click **`启动演示.cmd`** to try the demo or **`启动正式版.cmd`** to keep your records. You can run it offline without installing Docker, Python or Node.js.

Search for an ear tag to see which cage a mouse is in, who looks after it and which results are on file. To record new results, select the mice, paste your gel images into a board and enter the calls lane by lane. The archive links results to the crops and original images.

LazyMice-Manager 2.1.0 is based on **[Achuan-2/labmice-manager](https://github.com/Achuan-2/labmice-manager)** and retains the [GNU AGPL v3 license](LICENSE). Thanks to the original author and contributors. The interface and workbook headers are in Chinese. This guide includes the labels to look for.

<a id="contents"></a>
**Contents** · [Blank Excel template](templates/QiWuLab-Mice-Template.xlsx) · [Four-mouse practice file](templates/LazyMice-Manager-Starter.xlsx) · [Full guide](docs/guide.en.md)

| Goal | Jump to a section |
| --- | --- |
| Look around | [Everyday tasks](#features) · [Review and archive gels](#board) |
| Use Windows | [Portable ZIP](#portable) · [Extract and sign in](#portable-start) · [Stop and upgrade](#portable-data) |
| Run from source on Mac or Windows | [Local setup](#local) · [Download](#local-download) · [Prepare](#local-setup) · [Start](#local-start) |
| Use Docker or a phone | [Docker](#install) · [Download](#docker-get) · [Terminal](#docker-shell) · [Password](#docker-password) · [Sign in](#docker-start) · [iPhone / iPad](#mobile) |
| Practice and start fresh | [Import four mice](#practice) · [Remove demo data](#cleanup) · [Separate folders](#separate) · [Accidental demo import](#reset-demo) |
| Import your Excel file | [What is recognized](#recognition) · [Template](#excel) · [Make a copy](#excel-copy) · [Fill sheets](#excel-fill) · [Verify](#verify) |
| Maintain the system | [Troubleshooting](#help) · [Backups](#backup) · [Rebuild the ZIP](#portable-build) · [Credits and license](#credits) |

![Six mice selected across two strains. The lower toolbar includes direct genotyping and batch status changes](docs/images/mice.png)

*All screenshots use fictional records and simulated images. The green 鼠尾鉴定 button in the bottom bar opens the board for the six selected mice.*

> **Use a separate folder for practice.** The standard workbook initializes an empty database once. The demo button writes persistent records in both local live mode and Docker. Use a fresh folder and the blank template when you are ready to enter real data. If you already have a live installation, start with [backups](#backup).

<a id="features"></a>
## Everyday tasks

| Chinese menu | What you can do |
| --- | --- |
| 总览看板 · 我的首页 | See counts by room, cage occupancy, assigned mice and reminders. Strain managers get a personal view of their work. |
| 小鼠列表 | Search by tag, previous name, strain, cage and status. Review parents, generation, recipient and results. Change cages or statuses in bulk, enter a custom status for one or many mice, or open a genotyping board. |
| 笼位管理 | Find a rack and click a colored slot to see its occupants. Marking 分笼 records a status. Use 更换笼位 to update the actual location. |
| Litter 窝次 | Record an unnumbered litter as a count. When assigning tags, enter the actual IDs and the number still untagged in 登记已剪尾 or in the task completion form. Earlier estimates can be corrected. Duplicate and occupied tags are checked. |
| 剪尾与基因鉴定 | Review the queue, board drafts, archived batches and historical calls. A person reads each gel. Only confirmed results are written back. |
| 待处理项目 · 待办提醒 · 值班表 | Prepare work lists, record outcomes, check reminders and copy a duty summary. Copying does not send email. |
| 品系间移交 · 应急系统 · 变动日志 | Handle handovers and urgent items and review recorded changes. |
| 课题组成员 · 管理员设置 | Manage members, recipients, sign-in accounts, permissions and passwords. A strain manager works within the strains assigned to that account. |
| 数据导入导出 | Administrators can import and review records and back up the business database. Excel exports follow access permissions. A full backup also needs the account database, key and images. |

![Rack A in the housing room. Each colored cell shows a cage number, type and count](docs/images/racks.png)

*The full demo contains 12 cages. Eleven are in 饲养区, the room shown here. Switch to 观察区 for the other cage.*

<a id="portable"></a>
## Windows portable edition

This is a local, single-computer build for Windows 10 and 11 x64. The interface is in Chinese. On a Mac, choose [source setup](#local) or [Docker](#install).

<a id="portable-start"></a>
### Extract, launch and sign in

1. [Download the Windows ZIP](https://github.com/QIWU425/LazyMice-Manager/releases/download/v2.1.0/LazyMice-Manager-2.1.0-Windows-x64.zip). Look for `LazyMice-Manager-2.1.0-Windows-x64.zip`. The green **Code → Download ZIP** and the **Source code** links on the release page are source archives that require setup.
2. Right-click the ZIP in Downloads, select **Extract All** and choose a writable local folder with a short path, outside cloud sync or network drives. Open the extracted folder. You should see `START-HERE.txt`, `runtime`, `templates` and two launchers. Keep all files together.
3. Choose an entry below. Windows may hide the `.cmd` extension.

| Goal | Double-click | Sign in |
| --- | --- | --- |
| Explore 36 fictional mice | **`启动演示.cmd`** | Use `admin` and the temporary password beside it in the launcher window. The password changes with each run. |
| Start with an empty database | **`启动正式版.cmd`** | Set an 8–128 character password for `admin` on first launch. The value `admin123` is rejected. Input is hidden. Enter it twice, pressing Enter after each entry. Keep it for future logins. |

The default browser opens when ready. If it stays closed, keep the launcher running and open [demo on 18761](http://127.0.0.1:18761) or [live on 18762](http://127.0.0.1:18762) on the same PC. Enter the username under 账号 and the password under 密码, then click 登录. The service listens only on this computer.

**Want to try an Excel import?** The demo is populated. Extract another copy and double-click `启动正式版.cmd` in that separate folder to get an empty practice database. [Follow the four-mouse exercise](#practice). Run only one copy per port. The 一键导入演示 button in live mode saves records permanently. See [demo cleanup](#cleanup).

<a id="portable-data"></a>
### Stop, back up and upgrade

- Keep the console open. Closing the browser leaves the server running. Press `Ctrl+C` in the console to stop. If Windows asks `Terminate batch job (Y/N)?`, type `Y` and press Enter. Normal shutdown clears the temporary demo. Double-click the same launcher next time.
- Your live **`data`** folder is beside the launchers. It holds records, accounts, the sign-in key and gel images. Share the download link only. A used folder contains private data.
- To upgrade, stop the service, back up all of `data` and extract the new ZIP separately. Check compatibility. Before first launch, put a copy of the backed-up `data` folder beside the new launchers. Verify accounts, counts and archived images. Keep the original and backup. See [backups and upgrades](#backup).
- To check a download, type `powershell` in the address bar of the folder containing the ZIP and press Enter. Run `Get-FileHash .\LazyMice-Manager-2.1.0-Windows-x64.zip -Algorithm SHA256`. Compare its 64 hexadecimal digits with the [checksum file](https://github.com/QIWU425/LazyMice-Manager/releases/download/v2.1.0/LazyMice-Manager-2.1.0-Windows-x64.zip.sha256), ignoring case. If they differ, stop and download again from [Releases](https://github.com/QIWU425/LazyMice-Manager/releases).

[Back to contents](#contents)

<a id="local"></a>
## Run from source on Windows or Mac

**This setup is only for the source ZIP.** If you have the [Windows portable edition](#portable), skip this section. It contains the launcher scripts. You install the dependencies and build the web interface on your computer. After setup, double-click a launcher on Windows or run one terminal command on Mac. If your lab has already given you a URL and an account, sign in through your browser.

<a id="local-download"></a>
### 1. Download, extract and open a command window

1. [Download the source ZIP](https://github.com/QIWU425/LazyMice-Manager/archive/refs/heads/main.zip). Right-click and choose **Extract All** on Windows or double-click the archive on Mac. Open the extracted folder until you see `launch.py`, `backend`, `frontend` and `scripts` together.
2. Choose a permanent, writable local location outside cloud sync before setup. Live records will be stored in the project's `data` folder. To rehearse an Excel import, extract separate practice and live copies. Set up each copy independently.
3. Install **Python 3.13, uv and Node.js 22.16 or a compatible newer 22.x release with npm**. Python runs the server. The uv tool prepares the Python environment. Node.js and npm build the web interface. Open a new command window after installing them.
4. **Windows** — Open the folder containing `launch.py` in File Explorer. Type `powershell` in the address bar and press Enter. **Mac** — Press `Command + Space` and open Terminal. Type `cd` followed by a space, drag the folder containing `launch.py` from Finder into Terminal and press Return.

<a id="local-setup"></a>
### 2. Prepare each fresh copy once

Use only the block for your operating system. **Run one line at a time and wait for it to finish.** The initial downloads need internet access. The first three commands should print version numbers. If a command is missing, check the corresponding installation and reopen the terminal before continuing.

**Windows PowerShell**

```powershell
uv --version
node --version
npm.cmd --version
uv sync --project backend --frozen --no-dev --no-install-project
.\backend\.venv\Scripts\python.exe -I -B -S -X utf8 scripts/build_source.py
Set-Location -LiteralPath .\frontend
npm.cmd ci --no-audit --no-fund
npm.cmd run build
Set-Location -LiteralPath ..
```

**Mac Terminal**

```sh
uv --version
node --version
npm --version
uv sync --project backend --frozen --no-dev --no-install-project
backend/.venv/bin/python -I -B -S -X utf8 scripts/build_source.py
cd frontend
npm ci --no-audit --no-fund
npm run build
cd ..
```

Check that `frontend/dist/index.html` exists. **Leave the HTML file closed** and start the server below. The local launcher does not need Docker's `.env` file.

<a id="local-start"></a>
### 3. Choose how to start

| Goal | Windows file to double-click | Mac command from the folder containing `launch.py` | Open in your browser |
| --- | --- | --- | --- |
| Explore 36 preloaded demo mice | `启动演示.cmd` | `backend/.venv/bin/python -I -B -X utf8 launch.py demo` | [Temporary demo on 18761](http://127.0.0.1:18761) |
| Start empty and keep your records | `启动正式版.cmd` | `backend/.venv/bin/python -I -B -X utf8 launch.py live` | [Local live database on 18762](http://127.0.0.1:18762) |

- **Explore the demo.** Sign in as `admin` with the random password printed in the launcher window. Pressing `Ctrl+C` to exit normally removes your changes. Keep real records out of demo mode.
- **Practice importing.** Start **live mode in a separate practice folder** to get an empty database for the [four-mouse exercise](#practice). This practice data persists. Stop the service and follow [cleanup](#cleanup) when finished. The temporary demo is already populated and cannot accept a first import.
- **Keep real data.** Run live mode in the live folder. On first launch enter the administrator password twice at the prompt. You may not see characters as you type. Use 8–128 characters and avoid the rejected value `admin123`. Sign in as `admin` with this password on future visits.
- **Stop and reopen.** Keep the launcher window open while you work. Press `Ctrl+C` there to stop the server. Next time repeat step 3 only. Run one service per data directory. [Back up all of `data`](#backup) before updating or removing the project folder.

If setup fails, see [common problems](#help). Once the local service is running, go straight to the [import walkthrough](#practice) or the [gel board](#board). You can skip the Docker section.

[Back to contents](#contents)

<a id="install"></a>
## Install with Docker

For this option, install Docker only on the host computer. The build prepares the web interface, server and database dependencies for you. If you followed the [local setup](#local), skip this section.

<a id="docker-get"></a>
### 1. Get Docker Desktop and the project

1. **Windows** — Follow the [Docker Desktop for Windows instructions](https://docs.docker.com/desktop/setup/install/windows-install/). Enable WSL 2 if prompted, restart if requested and open Docker Desktop. Wait for the engine to be ready. Use Linux containers. Ask your IT administrator for help if your computer restricts installations.
2. **Mac (macOS)** — Open the Apple menu and choose **About This Mac**. Choose the Apple silicon download for an Apple M-series chip or the Intel download for an Intel processor. Follow the [Docker Desktop for Mac instructions](https://docs.docker.com/desktop/setup/install/mac-install/), drag Docker to Applications and open it. Wait for the engine.
3. [Download the project ZIP](https://github.com/QIWU425/LazyMice-Manager/archive/refs/heads/main.zip), also available from **Code → Download ZIP** on GitHub. In Windows right-click and select **Extract All**. On Mac double-click the ZIP. Open the extracted folder.
4. Open folders until you see `docker-compose.yml`, `Dockerfile`, `backend`, `frontend` and `templates` together. Name **that folder** `lazymice-practice`. Use a local folder outside shared or cloud-synced drives. Leave any previous installation and its `data` folder alone.
5. If you want to go straight to real records, extract a fresh copy into `lazymice-live` and follow the live settings below. Skip the practice, demo and cleanup steps.

<a id="docker-shell"></a>
### 2. Open a command window in the correct folder

**Windows** — In File Explorer click the address bar of that folder, type `powershell` and press Enter. Copy the following lines one at a time and press Enter after each.

```powershell
Get-Item -LiteralPath .\docker-compose.yml
docker version
docker compose version
```

**Mac** — Press `Command + Space`, search for Terminal and open it. Type `cd` followed by one space. Drag the project folder from Finder into Terminal, then press Return. Run these lines one at a time.

```sh
ls docker-compose.yml
docker version
docker compose version
```

The first line should find the Compose file. The second should print both Client and Server. The third should show a Compose version. If the file is missing, check for an extra folder inside the one you opened. If you only see Client, start Docker Desktop. It includes [Docker Compose](https://docs.docker.com/compose/install/).

<a id="docker-password"></a>
### 3. Set the initial password

In the same window run the two lines for your system. If you already have `.env`, open it and keep your existing settings. The dot at the start of the filename matters.

**Windows PowerShell**

```powershell
if (-not (Test-Path -LiteralPath .env)) { Copy-Item -LiteralPath .env.example -Destination .env }
notepad .env
```

**Mac Terminal**

```sh
cp -n .env.example .env
nano .env
```

Type your new password immediately after `ADMIN_PASSWORD=` with no spaces around the equals sign. Use 8–128 characters. The application rejects `admin123`. A password manager can generate 20 or more random letters and digits for you. This also avoids [Compose interpolation](https://docs.docker.com/compose/how-tos/environment-variables/variable-interpolation/) issues with characters such as `$` and `#`. Never post your password, `.env` or data to GitHub.

| Setting | Practice | Live |
| --- | --- | --- |
| `ADMIN_PASSWORD` | Choose and keep a unique password | Choose a different password. Changing this value does not reset an existing account |
| `QIWULAB_BIND` | Keep `127.0.0.1` | Host-only by default |
| `QIWULAB_PORT` | Change `18762` to **`18761`** | Keep **`18762`** to distinguish the two systems |

On Windows save with `Ctrl+S` and close Notepad. Make sure the name is `.env` without an extra `.txt`. On Mac in nano press `Control+O`, Return and `Control+X`. Use `Command+Shift+.` to show hidden files in Finder.

<a id="docker-start"></a>
### 4. Start and sign in

The first build needs internet access to fetch images and dependencies. Wait for the first command to finish before running the second.

```sh
docker compose up -d --build
docker compose ps
```

Look for `running` or `Up`, then wait for `healthy`. Open **[practice on port 18761](http://127.0.0.1:18761)** or **[live on port 18762](http://127.0.0.1:18762)** in a browser. Enter `admin` in 账号 and the password you set in 密码, then click 登录. Check the port in the address bar before importing anything.

For a version check, append `/api/health` to the address. Look for `ok` under `status` and `2.1.0` under `version`. To pause the service use `docker compose stop` and later `docker compose start` in the same folder. See [Docker's Compose start-up documentation](https://docs.docker.com/reference/cli/docker/compose/up/).

<a id="mobile"></a>
### Use an iPhone or iPad

An iPhone runs iOS and an iPad runs iPadOS. The phone or tablet is a browser client. A computer or server needs to host the application first.

1. Ask the administrator for a trusted internal HTTPS address and an account. Connect to the lab network or VPN as required. By default only the host can connect. On your phone `127.0.0.1` refers to the phone itself. Avoid publishing the container directly to the internet. See [Docker port publishing](https://docs.docker.com/engine/network/port-publishing/).
2. Open the address in Safari, sign in and tap the four-square icon at the upper left to open the menu on narrow screens.
3. Save the workbook with **Share → Save to Files**. As an administrator, open 数据导入导出. Under 上传 Excel 工作簿 tap 点击选择文件, browse Files and select the prepared `.xlsx`. Check its name before submitting. The device's menu labels may vary.
4. A computer is easier for reorganizing columns, batch selection and lining up lanes. If you use Numbers, export to Excel and recheck the tabs and headers. A `.numbers` file cannot be uploaded directly.

<details>
<summary>See the narrow-screen layout</summary>

<img src="docs/images/mobile-import.png" alt="Narrow browser view of the menu toggle, templates and upload area" width="300">

This shows a narrow desktop Chrome viewport. Your device provides its own file chooser.

</details>


[Back to contents](#contents)

<a id="practice"></a>
## Import four mice for practice

Use an empty practice installation. Check the folder and port first. If you only have access to a real colony, download the example to look at it and skip the upload.

1. Download the [four-mouse workbook](templates/LazyMice-Manager-Starter.xlsx). If GitHub opens a preview, click the download icon or **Download raw file**. The same file is in the project's `templates` folder. Leave it unchanged on the first run.
2. Sign in as `admin` and open 数据导入导出 (Import and export) on the left. Find 上传 Excel 工作簿 below the 首次建档 section. Skip the 一键导入演示 button for this exercise.
3. Click 点击选择文件 in the dashed box and open `LazyMice-Manager-Starter.xlsx`, or drag it into the box. Select just this file. Use 清空待上传列表 to clear a mistaken selection.
4. When the name appears below the box, press the **blue 开始解析并导入 button**. The orange 导入并恢复业务数据库 (.db) button restores a database and serves a different purpose.

![The selected practice filename and blue start button below the upload area](docs/images/import.png)

5. Check the Excel 导入结果 dialog for **1 strain, 2 cages, 4 tagged mice and 1 litter**. Click 新增 (added) to see the source rows. There are 10 rows in all, counting one member, one strain, two cages, four mice, one litter and one tag box.
6. Close the dialog to see 最近导入反馈 (latest feedback). Click 查看导入明细 to reopen the details. Expect **one genotyping record**. Mouse `QA003` has two results on the same record. The three untagged pups are counted separately as a litter.
7. In 小鼠列表 → 查看全部品系 find `QA003`. In 笼位管理 → 观察区 look for `C01` and `C02`. In 管理员设置 find `lin` and select 修改密码 to set a unique initial password. The workbook contains no passwords.

![Import feedback showing four new mice, two cages, one genotyping record, one litter and one tag box](docs/images/feedback.png)

**Want a larger example?** Use another empty practice instance or follow the cleanup steps below first. Choose **one** of two options. Click 一键导入演示 and confirm to generate a demo relative to today's date, or upload the [36-mouse workbook](templates/QiWuLab-Mice-Demo.xlsx) to use its saved dates. Expect 3 strains, 12 cages, 36 tagged mice, 15 untagged pups in 3 litters, 30 genotyping records and 3 strain managers. **Both options save records permanently in a standard Docker deployment.**

<a id="cleanup"></a>
## Remove demo data and start fresh

First identify how you ran the demo. **If any real records, accounts or images are mixed in, or you are unsure, stop here.** Make a [full backup](#backup). Never delete groups of mice based on prefixes, names or strains. Version 2.1.0 has no automatic way to separate fictional and real data safely.

| What you did | How to clean up |
| --- | --- |
| Only downloaded an example | Close the file and remove your downloaded copy if you wish. No server records were created. |
| Started 启动演示.cmd or `launch.py demo` | Press `Ctrl+C` in the launcher window and wait for a normal exit. This cleans up the temporary database. Starting demo mode again creates another demo. Use live mode for an empty database. An abrupt shutdown can leave a temporary folder under `work`. |
| Used Docker and imported a practice workbook or clicked 一键导入演示 | Files persist in this project's `data` folder. Closing the browser, restarting or removing the container will not empty it. Follow the steps below. |
| Used `启动正式版.cmd` or `launch.py live` for practice only | Stop with `Ctrl+C`. Once stopped, rename the whole `data` folder to an unused name like `data-practice-backup`. Start live mode again and set a new password. Confirm the list is empty. Keep the backup until you are sure it contains only disposable practice records. Skip the Docker commands below. |

<a id="separate"></a>
### Docker with separate practice and live folders

1. Open a command window in `lazymice-practice`. Run `docker compose ps` and check the practice port. Run `docker compose down` there. This removes the project's containers and leaves the [host bind mount](https://docs.docker.com/engine/storage/bind-mounts/) in place. See [Compose down](https://docs.docker.com/reference/cli/docker/compose/down/).
2. **Extract the original ZIP again** into `lazymice-live`. Copying the running project would also copy the demo. Follow the installation steps with a fresh `.env`, a different password and port `18762`.
3. Sign in to the live installation. Expect zero mice and no practice strains or demo managers. After verifying that the old practice folder contains only disposable examples, move **`lazymice-practice`** to the Windows Recycle Bin or Mac Trash. Keep `lazymice-live`. Leave the discarded folder recoverable for now.

<a id="reset-demo"></a>
### Docker with only demo data in a live folder

These steps assume the default `./data:/app/data` mount. For a NAS, a custom mount or a shared installation, ask the person who maintains the service to verify the actual location first.

1. In the folder with `docker-compose.yml` run `docker compose ps`, check the port and run `docker compose down`. Confirm that no other service uses this data.
2. In File Explorer or Finder, **rename the entire `data` folder to `data-practice-backup`**. Use a different unused name if that one exists. Never merge or overwrite directories. If you cannot find `data`, stop and check the mount. This step sets aside the accounts, signing key, records, originals and crops together.
3. Create an empty folder named `data` in the same location. Keep `.env` and check its initial password. Run `docker compose up -d --build`. The new database uses that password.
4. Refresh the browser and sign in again. Expect zero mice and only the initial administrator. Then import your own workbook. Only move **`data-practice-backup`** to the Recycle Bin or Trash once you are certain it contains nothing you need.
5. To undo a mistaken rename, stop the service immediately. Set the new `data` aside with a separate name, restore the old folder's name to `data` and restart. Never combine individual files from the two folders.

Deleting demo mice one by one can leave members, tag boxes, gene settings and the initialization marker in place. If the data is mixed, keep the entire current folder and your pre-import backup. Reconcile subsequent records and images separately before deciding what to restore.

[Back to contents](#contents)

<a id="recognition"></a>
## What an existing Excel file can import automatically

**For an initial live import, move your columns into the blank template.** The application applies fixed matching rules. It cannot reliably interpret arbitrary layouts, colors, merged cells, comments or embedded images. There is no column-mapping wizard or automatic reading of gel images.

| File | How the importer handles it | What to do |
| --- | --- | --- |
| Completed standard template | Checks the whole workbook, links each mouse to a strain through its cage and maps each result to a named gene. A failed validation leaves the database unchanged. | Collect all strains in one workbook. Upload it alone to an empty instance. |
| Custom worksheet | A fallback looks for 编号 and either 品系 or 基因 in the first row. It can also pick up sex, date of birth, parents and recipient. Other columns can be ignored. | Test in isolation and compare every field you rely on. Prefer the standard template for initial setup. |
| Recognized historical layout | Some readers use sheet names and labels. Others depend on fixed column positions. An import may add, supplement, skip or partially import records. | Back up first and test on a copy. Renaming a sheet alone is risky. |
| `.xls`, `.csv`, `.numbers` or encrypted file | The upload expects a readable `.xlsx`. Changing the extension does not convert it. | Open the original and save an Excel workbook. Paste the values into the standard template by column. |

**A row tested in a custom worksheet**

| 编号 | 品系 | 性别 | 出生日期 | 笼号 | 结果一 | 领取人 | 鉴定日期 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| ZZ001 | S01 | F | 2026-04-05 | C02 | HE | 林晓 | 2026-04-28 |

In a sheet named 原始登记, version 2.1.0 imported `ZZ001`, `S01`, `F`, the date of birth and the recipient. **The cage, HE result and test date were missing.** In the same workbook a sheet with 鼠号 in place of 编号 and a sheet using only English headers such as `Mouse ID / Strain` created no mice. 信息汇总 was listed as historical reference material. A success message alone cannot tell you whether every column made it across.

<details>
<summary>How old-format matching works</summary>

- The presence of 填写说明 or at least three standard data sheet names triggers strict template detection. Leave the version marker in cell A1 of 填写说明 intact. The filename may change.
- The fallback looks for the first header containing 编号 and the first containing 品系 or 基因. An early 品系编号 column may be mistaken for a mouse ID. Additional labels include 性别, DOB, 出生, 生日, 父母, 拥有者, 领取 and 责任人. Only some missing fields can be filled on an existing record.
- 小鼠档案 uses named columns with several positional fallbacks. 小鼠笼位信息 expects the cage in A, strain in B, sex in D, mouse IDs in E–J and birth date in K.
- Sheets containing 基因鉴定 or 鉴定结果 can use 编号 or 耳标 and up to three historical result columns such as 基因型1 or `Genotype 1`. The standard workbook uses two result columns with different names.
- 临时区, 繁育01, 繁育区, 转鼠 and 引物 have dedicated layouts. 繁育小鼠, sheets containing 信息汇总 and some other reference layouts are excluded from the ordinary current-mouse fallback. An unrecognized sheet may produce no row-level error.
- Old names differing only by capitalization can be consolidated. A missing strain on a three-result sheet can only be inferred in limited cases such as a unique match of three named markers to a configured strain. Supply explicit strain information.
- See the [legacy reader](backend/app/services/importer.py) and [standard workbook validator](backend/app/services/standard_validation.py).

</details>


<a id="excel"></a>
## Move your data into the standard workbook

<a id="excel-copy"></a>
### Step 1. Keep the original and prepare a clean copy

1. Back up the original spreadsheet. Download the [blank template](templates/QiWuLab-Mice-Template.xlsx) or sign in as an administrator and choose 数据导入导出 → 下载空白模板. Save a copy as `first-import.xlsx`. Open the [practice workbook](templates/LazyMice-Manager-Starter.xlsx) beside it for reference. Leave the fictional rows out of your live file.
2. Look at the tabs at the bottom of Excel. Keep all seven names unchanged. They are 填写说明 (instructions), 成员 (members), 品系 (strains), 笼位 (cages), 小鼠 (mice), 整窝 (litters) and 耳标盒 (tag boxes). Do not add tabs, reorder columns or translate headers. The `QiWuLab Mice` text in A1 of 填写说明 identifies the compatible template version.
3. Row 1 contains headers. Start entering data in row 2. Dark blue headers mark required fields. Teal headers are optional or required under specific conditions. If unused, leave the headers on 整窝 and 耳标盒. Each of the other four data tabs needs at least one row.
4. Split cells containing multiple mice into one row per mouse. Replace information conveyed by colors or merged cells with explicit values. Verify missing required data. Never invent dates, parents or results.
5. **Copy one column at a time** while preserving row order. Format identifiers as Text to retain leading zeros. Copy with `Ctrl+C` on Windows or `Command+C` on Mac. Select the first destination data cell, then choose **Home → Paste → Values** or **Paste Special → Values**. Leave out source headers, formulas, links and pictures. Never sort a single column in isolation.
6. Use dates like `2026-04-05` without times or future dates. Save an unencrypted `.xlsx` without macros, external links, formulas, errors or Boolean values. Limit the file to 8 MB, 40 MB uncompressed, 10,000 data rows per sheet and 100 members.

<a id="excel-fill"></a>
### Step 2. Fill the sheets in order

Follow one mouse, `QA003`, through the practice file. Member `lin` manages strain `S01`. Cage `C02` belongs to that strain. Enter `C02` for the mouse and the system finds its strain and the corresponding genes.

**1. 成员 — members**

| 账号 | 显示名 | 角色 | 邮箱 |
| --- | --- | --- | --- |
| lin | 林晓 | 品系负责人 | |

- 账号 is the login, 显示名 the display name, 角色 the role and 邮箱 the optional email. Start a login with an English letter. Use letters, digits, hyphens or underscores, up to 64 characters. Logins and display names must each be unique. Leave passwords out of the workbook.
- Choose 品系负责人 for a new strain manager. 管理员 can only reference an existing administrator. Match the exact spelling, case, display name and role of any existing account. Use `lin` in other tabs where an account is required.

**2. 品系 — strains**

| 品系编号 | 负责人账号 | 基因一 | 基因二 | 说明 |
| --- | --- | --- | --- | --- |
| S01 | lin | QwBlue | QwGold | 虚构品系，仅用于练习 |

Enter one strain ID, one responsible login, one or two different gene names and an optional description per row. `QwBlue` and `QwGold` are fictional names. Mouse-specific results such as `WT` go on the 小鼠 sheet. Add co-managers and any extra genes in the application after setup. Preserve extra results separately and enter them after setup. Keep the existing columns unchanged.

**3. 笼位 — cages**

| 笼号 | 品系编号 | 房间 | 笼架 | 行号 | 列号 | 笼型 | 性别 | 容量 | 合笼日期 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| C01 | S01 | 观察区 | A架 | 9 | A | 繁育笼 | M/F | 4 | 2026-03-01 |
| C02 | S01 | 观察区 | A架 | 9 | B | 同性笼 | F | 4 | |

- Columns are cage ID, strain ID, room, rack, row, column, cage type, sex, capacity and pairing date. Cage IDs must be unique across rooms. New racks run from 9 down to 1 and A through H. Each slot holds one cage. Capacity is 1–100 and must cover the tagged occupants.
- A breeding cage (繁育笼) requires `M/F`, a pairing date and exactly one male and one female on the mouse sheet. Leave their recipients blank. Neither birth date may be later than the pairing date.
- For a single-sex cage (同性笼) use `M` or `F`. For a mixed cage (混合笼) use `M/F`. Leave the pairing date blank for both types.

**4. 小鼠 — mice**

The first four columns are required. The table below is split for readability. In Excel each mouse still occupies one row.

| 耳标 | 笼号 | 性别 | 出生日期 | 代次 | 父本 | 母本 |
| --- | --- | --- | --- | --- | --- | --- |
| QA001 | C01 | M | 2025-10-01 | F1 | | |
| QA002 | C01 | F | 2025-10-03 | F1 | | |
| QA003 | C02 | F | 2026-04-05 | F2 | QA001 | QA002 |
| QA004 | C02 | F | 2026-04-05 | F2 | QA001 | QA002 |

Continue to the right on the `QA003` row. Leave the last five cells empty for `QA004`.

| 结果一 | 结果二 | 鉴定日期 | 领取人账号 | 备注 |
| --- | --- | --- | --- | --- |
| WT | HE | 2026-04-28 | lin | 演示已领取 |

- 耳标 is the ear tag. Use 1–8 English letters followed by 1–8 digits, with a numeric value from 1 to 1,000,000. `QA1` and `QA001` are duplicates. If an old ID needs conversion, keep a unique mapping and preserve the original ID in your notes. Match all references exactly.
- Enter cage, sex (`M` or `F`), date of birth, optional generation and optional sire and dam tags. Sex must fit the cage. Each named parent needs a record on the same sheet, with the right sex, the same strain and an earlier birth date.
- 结果一 and 结果二 follow the order of the two genes. Here `QA003` gets `QwBlue = WT` and `QwGold = HE`. If only gene two has a result, leave the first result empty. A second result requires a second gene.
- Fill 鉴定日期 whenever a result is present. It cannot precede birth. With no results, leave both cells and the date empty. Avoid placeholder words. There is one test date per row. Keep earlier tests and different batches in your original records for separate reconciliation.
- 领取人账号 is the optional recipient login from 成员. An empty cell means unassigned. Use 备注 for notes. Back up old gel images separately. The workbook does not import them.

**5. 整窝 — untagged litters, optional**

| 笼号 | 出生日期 | 未编号数量 | 代次 | 备注 |
| --- | --- | --- | --- | --- |
| C01 | 2026-05-10 | 3 | F2 | 尚未编号，独立计数 |

Enter the breeding cage, birth date, number still untagged, optional generation and notes. Birth must be after the pairing date. Use one row per cage per date, with a count from 1 to 100. Exclude mice already entered individually.

**6. 耳标盒 — tag boxes, optional**

| 前缀 | 首号 | 所属笼号 |
| --- | --- | --- |
| QA | 1 | C01 |

Use a 1–8 letter prefix, the first number of a box of 100 (such as `1`, `101` or `201`) and its assigned cage. The next unused tag may differ from the box's first number. The cage supplies the room and strain. Only one box per prefix can be active in a room.

<a id="verify"></a>
### Step 3. Rehearse and verify the live import

1. Test a copy in a separate empty instance. Follow your lab's access rules for any copy of real data. Upload the **same complete workbook** by itself into the empty live system once you have checked the trial. A few sample rows would already consume the live system's first import.
2. Follow the [upload steps](#practice) as an administrator. Reconcile counts by worksheet. Check 补充/更新 (updated), 重复跳过 (skipped), 失败 (failed) and ignored sheets. For a standard template error, fix the specified sheet, row and column and resubmit. A legacy file might have partially succeeded, so check the database first.
3. In 小鼠列表 check the first, middle and last records for full tags, sex, birth dates, parents, recipients and result order. Locate the cages under 笼位管理. Check the untagged total separately in Litter 窝次.
4. Set a password for each new manager under 管理员设置. Ask them to check their strain access. Save the original workbook and make a full backup. Use the application for subsequent additions, moves and results.

[Back to contents](#contents)

<a id="board"></a>
## From images to archived calls

1. In 小鼠列表 select tagged mice and click **鼠尾鉴定**. You can select across strains. This opens a board without creating a task. Use 上样顺序 to arrange the samples.
2. Drag or choose PNG, JPEG or WebP files. You can also click blank space on the board and paste with `Ctrl+V` or `Command+V`. Use 框选 for a rectangle or click points with 折线圈选 and close the polygon at its first point. The cut affects the selected region of that image only.

![A polygon around the upper part of one simulated image leaves the other image untouched](docs/images/polygon.png)

3. Select the relevant tests for each strain on the right. Multiple selections and custom names are supported. Drop crops into the matching boxes. The board stays open so you can finish arranging all images before opening a crop.

![Two crops assigned to separate tests while the main board remains open](docs/images/desk.png)

4. In 纠偏与标注, rotate, crop, zoom or annotate. In 泳道判读 drag a lane number to align it, or use the middle handle to move the row together. At the first lock, enter your own reference sizes for each label. The reference stays visible in the upper right.
5. Fill tags in loading order and drag a tag to adjust its assignment. **A person makes the calls.** `W / H / K / O` enter `WT / HE / KO / HO`. Use `+` for `Y/+` and `-` for `Y/-`. Enter custom values or paste an Excel row or column and review the preview.

![Manual calls below lane numbers, mouse tags underneath and a fictional reference at the upper right](docs/images/reader.png)

6. Click **保存并返回** to save your changes in the reader, then **核对归档** to review the archive. Unsaved edits inside the reader are outside the board draft. Confirm any overwrites separately. Archiving creates a batch for each strain and updates only the confirmed results. You can trace a call back to the crop, composite and originals.

[Full board instructions, shortcuts, file locations and historical batches](docs/guide.en.md#board)

[Back to contents](#contents)

<a id="help"></a>
## Common problems

| Symptom | What to check |
| --- | --- |
| The portable ZIP has no launcher or reports a missing runtime | Check for the Windows x64 ZIP and extract everything to a new folder. Read [first launch](#portable-start). |
| Source build missing dependencies or launcher | Check for `launch.py` in the current folder and follow the [local setup](#local) there. If you moved the project, prepare the environment again in the new location. |
| The source build reports 前端尚未构建 | Check that the frontend build finished successfully and `frontend/dist/index.html` exists, then restart the launcher. |
| Local port already in use | Check for an existing launcher window or Docker service. Run only one service per data folder. |
| Docker command missing or engine unreachable | Only the Docker option needs this command. Open Docker Desktop, wait for it to start and reopen the command window. Look for Server in `docker version`. |
| Missing configuration or password | Check for `docker-compose.yml` and `.env` in the same folder. Look for an unwanted `.txt` extension and an empty `ADMIN_PASSWORD`. |
| Docker page does not open | Run `docker compose ps` and `docker compose logs --tail=80`. For a port conflict, change `QIWULAB_PORT` and run `docker compose up -d` again. Update the URL too. Redact accounts, file paths and credentials before sharing logs. |
| Export only | Sign in as an administrator to import. |
| Already initialized or existing records | Check the port and folder. For a demo-only instance follow [cleanup](#cleanup). Keep live data and add records through the application. |
| Wrong headers, version or extra columns | Paste values into a fresh template. Check the instructions tab, headers and formatting left in unused columns. |
| Missing cage, manager or parent | Match spelling, capitalization, spaces and leading zeros. Use login names and complete tags. Create a separate row for every referenced parent. |
| Unexpectedly empty database | Do not initialize it yet. Verify the URL, project folder, mounted `data` location and previous backups. |

<a id="backup"></a>
## Backups and upgrades

- For local live mode, press `Ctrl+C` in the launcher window and wait for the server to stop. Copy the entire `data` folder next to `launch.py` to a safe separate location, then restart the [portable edition](#portable) or [local source version](#local). Temporary demo changes stay out of this directory.
- Docker mounts the project's `data` folder at `/app/data`. Ask everyone to pause data entry. Run `docker compose stop` and confirm the service has stopped. Copy the **whole folder** to a secure separate location. Resume with `docker compose start`.
- Preserve `mouse-manager.db`, `accounts.db`, the hidden `.secret_key`, any SQLite sidecar files and the full `鼠尾鉴定` tree including originals, crops, source indexes and composites. Keep `.env` and the matching version separately and securely. Excel is for review. A business database export omits sign-in accounts, keys and images.
- Keep the previous version and a complete pre-upgrade snapshot. Test the new version on a separate copy and check accounts, counts, historical batches and original images. Never run two services against the same directory. Older batches and drafts remain viewable. Drafts are not automatically converted to new boards.
- [Build, test and maintenance guide](docs/guide.en.md#development) · [Changes and attribution](NOTICE.md) · [License text](LICENSE)

<a id="portable-build"></a>
### Rebuild the Windows package

Use a clean copy of the [source ZIP](https://github.com/QIWU425/LazyMice-Manager/archive/refs/heads/main.zip) with Python 3.13 and Node.js 22.16.0 on Windows x64. This section is for people building the release. Users of the portable ZIP can skip it.

```powershell
cd frontend
npm ci --ignore-scripts --no-fund --no-audit --registry=https://registry.npmjs.org/ --replace-registry-host=always
npm run build
cd ..
py -3.13 -I -S -B -X utf8 scripts/build_windows.py
py -3.13 -I -S -B -X utf8 scripts/check_windows.py work/windows-release/LazyMice-Manager-2.1.0-Windows-x64.zip
```

The builder checks the embedded Python download and the wheels from [the lockfile](backend/uv.lock) against pinned SHA-256 values. It includes the matching source and licenses. The ZIP and checksum go into `work/windows-release`. The test extracts a disposable copy next to them and checks login, an Excel import, a live restart and demo cleanup. Distribute only the ZIP and its checksum.

[Back to contents](#contents)

<a id="credits"></a>
## Credits and license

- **Original project** · [Achuan-2/labmice-manager](https://github.com/Achuan-2/labmice-manager) and its contributors
- **Project maintainer** · [QIWU425](https://github.com/QIWU425)
- **AI co-author** · OpenAI Codex contributed to implementation, regression testing, bilingual documentation and examples.

LazyMice-Manager is an independently maintained derivative. Changes include structured Excel onboarding, racks and litters, bulk updates, the manual gel board and image traceability. Original and third-party rights remain with their respective owners. See [NOTICE.md](NOTICE.md).

The project uses the [GNU Affero General Public License v3](https://www.gnu.org/licenses/agpl-3.0.html). The sign-in page offers the license and corresponding source for the deployment. If you modify the software and provide it over a network, keep the source offer available to users and provide the corresponding source for the running version as required by the license.

[Back to contents](#contents)
