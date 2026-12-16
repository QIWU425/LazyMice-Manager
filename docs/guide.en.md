# LazyMice-Manager 2.1.0 user and maintenance guide

[English home](../README.en.md) · [中文指南](guide.zh-CN.md) · [Install](../README.en.md#install) · [Import Excel](../README.en.md#excel) · [Remove demo data](../README.en.md#cleanup)

Use this page after signing in, or when maintaining your own deployment. The images, tags and reference values are fictional examples.

<a id="board"></a>
## Manual gel board

The board is the editing workspace in this version. Historical batches and old batch drafts remain available to read. Old drafts do not automatically become new boards. Finish them in the previous version before upgrading if further edits are necessary. A creator who is a strain manager needs continuing permission for all strains on the board. Administrators can review the boards.

1. Select tagged mice in 小鼠列表 and choose 鼠尾鉴定. 跨品系选鼠 keeps selections across strains. Add mice on the board with ＋选鼠 or start from the pending list. Assign tags to unnumbered litters in Litter 窝次 first. Creating a board does not add a task or backfill a sample date.
2. Open 上样顺序. Drag a row, type a position or use the arrows. This sequence fills empty lanes by strain. Existing assignments keep their positions.
3. Choose images, drop them or focus blank board space and press `Ctrl+V` on Windows or `Command+V` on Mac. Pasting while editing text, in a dialog or on an archived board does not add an image. Scroll to zoom and drag blank space to pan.
4. Drag a rectangle with 框选 or place straight segments with 折线圈选. Click the first point, double-click the last, press Enter or click 闭合切割 to close the shape. Backspace removes a vertex. Esc cancels. Points can snap to the boundary. You can move, cut or undo pieces separately. The original file remains intact.
5. Under 品系与切片 choose the tests for each strain. Use multiple boxes, select all, or enter a custom name. Unselected tests keep their old results. Board choices do not change the strain's global settings. A temporary custom name must stay selected to persist unless already configured or present in history.
6. Drop a crop into a highlighted box, or select the piece and click the box. All other images remain available for cutting. You can assign multiple crops to the same test. Click a crop when ready. Deselecting a populated test after confirmation returns its pieces to the board and clears their adjustments, annotations, assignments and draft calls.
7. In 纠偏与标注 drag around the center, rotate 90°, nudge by 0.5° or enter an angle in 0.1° steps. Marks rotate with the image. The optional grid stays out of the saved image. A confirmed crop fits the view proportionally. Here 100% means fit to window. Zoom between 25% and 800%, pan with 平移, Space-drag or the middle mouse button, then exit pan mode to edit. Use 适应窗口 to reset. Zoom leaves the saved dimensions unchanged.

![Rotation and annotation controls above the optional reference grid](images/grid.png)

8. In 泳道判读 set the lane count. Drag a numbered label to position one lane. Use Shift-drag or 滑选多道 to move a group. The outer handles resize the row. The middle handle translates it without changing spacing. Before locking, use `M`, `P`, `N` and `E` for marker, PC, NC and empty lanes.
9. At first lock enter one reference size per result label, or open 设置 in the upper right. Use positive integers in bp, joining multiple values with `+`. Add or remove labels to match your own records. A reference is reusable by the same account for that strain and test. Changes leave existing archives intact.
10. After locking, click 按上样顺序填鼠号 to skip reserved lanes and mice already bound to that test. Drag tags or bottom cards to change assignments. Dropping on an occupied lane swaps tags, while calls stay with their lanes. Moving to an empty lane clears the call at the origin. Confirm any changes affecting calls. To adjust alignment only, use 微调位置.
11. Type `W` for WT, `H` for HE, `K` for KO, `O` for HO, `+` for Y/+ and `-` for Y/-. On a US keyboard use Shift and equals for plus. The keypad also works. Calls fit below lane numbers. Use arrow keys to navigate and Backspace to clear. Enter custom text and press Enter, or paste a row or column from Excel. Preview it before confirming. Pasting starts at the current lane and follows assigned tags. Blank cells preserve previous values. The software does not infer results from images.
12. Click 保存并返回 before leaving the reader. The board saves draft changes and assigned pieces, but unsaved reader edits are separate. 保存参照 saves account preferences separately. Reopen a board from 剪尾与基因鉴定.
13. Click 核对归档 and check each crop, lane, tag and prior result. Overwrites require separate confirmation. Supply images or deselect unused tests. Each assigned crop needs at least one call. Return unused crops to the canvas. The archive writes explicit calls only, creates one batch per strain and commits the archive together.

### Find a source later

- 定位切片 shows where a crop came from on the original. From a batch you can return to the board, check lanes and export a labeled image.
- Under the current data directory, `鼠尾鉴定/<strain>/<date>/` contains assigned PNGs plus JSON and CSV records. Annotations are saved with the crop. Lane positions, tags and calls are also stored as structured data.
- `鼠尾鉴定/来源图库/<date>/<board-id>/` holds the original files. The archive creates `来源总图.png` in upload order with names and dimensions and `来源索引.json` with checksums, selection shapes, adjustments, lanes and batches. Download the originals for full resolution. The composite uses scaled previews.
- Each board supports up to 500 tagged mice, 20 originals and 120 pieces. A piece supports up to 100 lanes. PNG, JPEG and WebP are accepted up to 20 MB, 32 million pixels and 16,384 pixels on the longest side. The limits are 20 tests per strain and 20 pieces per test.

## Litter counts and statuses

- In 小鼠列表 → Litter 窝次 → 登记已剪尾 or the task completion form, enter actual tags. `K27, K28-K37` represents 11 mice. The estimate and suggested sequence are references. Invalid, duplicate and occupied IDs are flagged.
- Enter how many remain untagged after this step. Use zero when all are tagged. The count combines earlier tagged mice, valid new tags and the current untagged remainder. A litter whose original size was unknown can still be processed.
- Select up to 500 mice and choose 直接修改 → 批量设置状态. Enter the status, date and notes. Marking 分笼 records the status only. Move the mice with 更换笼位. Removal statuses require a reason and confirmation. A conflict cancels the batch.
- For one mouse click its status label and choose ＋ 自定义状态. Custom names up to 32 characters also work for batches. You can reuse eight recent names from authorized strains. The newest status by date is shown. Older entries remain in the record.

## Accounts and the full demo

Administrators can rename the system, manage logins and hand over strains in 管理员设置. Existing custom system names are retained. Managers have their own working view, and collaboration views also exist. For fully independent teams use separate deployments and separate data directories.

| Login | Role or strain | Fictional markers | Tags |
| --- | --- | --- | --- |
| admin | Administrator | — | — |
| jack | 106 | QwLuma, QwIris | QA001–QA012 |
| Luccy | 309 | QwNiva, QwGlint | QB001–QB012 |
| Tank | 410 | QwEcho, QwWave | QC001–QC012 |

The full demo has 36 tagged mice across three strains, 12 cages, three litters containing 15 untagged pups, 30 genotyping records, three breeding cycles and three tag boxes. In 值班表 you can copy the day's summary with 复制本楼汇总. It does not send email. Try the board with simulated images of your own.

There are no fixed public passwords. The temporary local launcher prints random passwords. After importing through Docker, set passwords for the new managers in 管理员设置. The smaller four-mouse workbook has only one manager, `lin`. Use these workbooks separately.

## Upgrade and rollback

1. Keep the old version, configuration and a [complete matching data snapshot](../README.en.md#backup). Stop the old service before copying. Never run two services against one directory.
2. Test the new version in a separate folder with a copy of the data and a different port. Credentials come from the existing account database. Verify access, counts, litters, older batches and images.
3. For a 2.0.x business backup the restore process builds missing board tables on a temporary copy and validates it. The business database does not include images, the account database or the signing key. Keep the matching originals, indexes, crops and archives.
4. Switch only after checking the test copy. For rollback stop the new service and preserve its current data separately. Restore the old version with its matching pre-upgrade backup. Check unrelated systems for compatibility on copies first.

<a id="development"></a>
## Build and test from source

For normal use follow the [Docker guide](../README.en.md#install). GitHub ships editable source. Build the frontend and prepare the environment before running the local launchers. Start in a clean project directory containing `docker-compose.yml`.

### Prepare the environment

Use Python 3.13, uv, Node.js 22.16 or a compatible newer 22.x release and npm. The supplied locks reference the npm mirror and Aliyun PyPI mirror, so the build needs access to those hosts. Substitute `python3` or `py -3.13` on the first line if appropriate.

```sh
python -I -B -S scripts/build_source.py
uv sync --project backend --frozen --no-dev --no-install-project
cd frontend
npm ci --no-audit --no-fund
npm run build
npm test
cd ..
```

### Local launchers

On Windows use 启动演示.cmd for a temporary demo or 启动正式版.cmd for live use. Alternatively choose one PowerShell command below. Stop one mode before starting the other.

```powershell
.\backend\.venv\Scripts\python.exe -I -B -X utf8 launch.py demo
.\backend\.venv\Scripts\python.exe -I -B -X utf8 launch.py live
```

On macOS or Linux choose one line.

```sh
backend/.venv/bin/python -I -B -X utf8 launch.py demo
backend/.venv/bin/python -I -B -X utf8 launch.py live
```

- `demo` runs on [local port 18761](http://127.0.0.1:18761) with a temporary `work/demo-*` folder and four random passwords printed in the terminal. Exit with `Ctrl+C`. A forced exit can leave temporary files behind. Keep real records out of this mode.
- `live` defaults to [local port 18762](http://127.0.0.1:18762) and uses `data`. Set the first `admin` password interactively. The application neither scans your spreadsheets nor loads examples automatically.
- The local launcher runs independently of the Docker `.env`. Choose one way to run each data directory. If a port is busy, check for an existing instance.

### Project checks

Use a separate test checkout with no live files or inherited production environment variables such as `DATA_DIR`. The following paths are for macOS and Linux. On Windows PowerShell replace `backend/.venv/bin/python` with `.\backend\.venv\Scripts\python.exe`.

```sh
backend/.venv/bin/python -B -m unittest discover -s backend/tests -p 'test_*.py'
backend/.venv/bin/python -B scripts/check_demo.py starter
backend/.venv/bin/python -B scripts/check_demo.py upload
backend/.venv/bin/python -B scripts/check_demo.py button
backend/.venv/bin/python -B scripts/check_demo.py local
backend/.venv/bin/python -B scripts/check_demo.py edited
backend/.venv/bin/python -B scripts/check_demo.py race
```

`starter` checks the four-mouse workbook, linked values and duplicate import protection. The remaining flows check uploaded files and rollback, the demo button, temporary local demo, edited workbooks and concurrent initialization. Each uses an isolated database. The frontend tests run with `npm test` above.

### Docker and corresponding source

- Use distinct folders, ports and [Compose project names](https://docs.docker.com/compose/how-tos/project-name/). Review NAS mounts carefully. The entry point recursively adjusts ownership and permissions on `/app/data` before dropping privileges. Mount only a dedicated data folder.
- The default host address is `127.0.0.1`. For multiple devices use an administrator-managed HTTPS reverse proxy and limit network access. Use a single writer process per data directory.
- Docker builds `source/QiWuLab-Mice-source.zip`. The legacy filename, workbook signature, `QIWULAB_*` variables and some internal names are retained for compatibility. The archive includes editable source, lockfiles, build scripts, instructions, sample screenshots and workbooks. The running server only serves a prebuilt archive.
- Review `scripts/build_source.py` and `scripts/source-files.txt` when changing the set of files. In `.dockerignore` the first rule is `**`, followed by the same paths in order, each prefixed with `!`. Keep real `.env` files, databases, backups, keys and uploaded images out of these lists. Review example files before changing a workbook digest.
- Build in a fresh directory after changes. The archive script refuses to replace a different existing archive. Check `/api/health`, `/api/about/license`, `/api/about/source` and `/third-party-licenses.md`, and verify that the ZIP can rebuild the running version.
- Based on [Achuan-2/labmice-manager](https://github.com/Achuan-2/labmice-manager). See the [license](../LICENSE) and [notices](../NOTICE.md).
