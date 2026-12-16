# LazyMice-Manager 2.1.0

## 项目来源与修改

本项目是 [Achuan-2/labmice-manager](https://github.com/Achuan-2/labmice-manager) 的独立衍生版本，由 [QIWU425](https://github.com/QIWU425/LazyMice-Manager) 维护。感谢 Achuan-2 和上游贡献者。保留上游的 [GNU Affero General Public License 第 3 版](LICENSE)，原作者和第三方的权利归各自所有。本项目没有获得上游官方背书。

2026 年 12 月 16 日，在 QiWuLab Mice 2.1.0 的基础上发布 LazyMice-Manager。主要变化为公开项目名和默认显示名称、双语说明、虚构数据截图、四只小鼠的标准工作簿和回归检查、从公开源码直接构建 Docker 镜像及对应源码下载包。保留已有的数据库路径、模板版本标记、兼容的内部接口与环境变量。以下记录保留此前的版本沿革。

## Origin and changes

LazyMice-Manager is an independent derivative of [Achuan-2/labmice-manager](https://github.com/Achuan-2/labmice-manager), maintained by [QIWU425](https://github.com/QIWU425/LazyMice-Manager). We thank Achuan-2 and the upstream contributors. We retain the [GNU Affero General Public License version 3](LICENSE). Original and third-party rights remain with their respective owners. No upstream endorsement is implied.

On 16 December 2026 the public version of QiWuLab Mice 2.1.0 was named LazyMice-Manager. Changes include the default product name, bilingual guides, screenshots using fictional data, a four-mouse practice workbook and regression check, and a Docker build that generates the corresponding source archive. The previous template signature, database paths, internal APIs and environment variables remain compatible.

Earlier changes include structured Excel onboarding and account setup in 2.0.0, corrected litter counts and bulk status edits in 2.0.1, and a manual multi-image gel board, archived sources and custom statuses in 2.1.0. See the [English guide](docs/guide.en.md). The service offers the license and corresponding source from the sign-in page. The frontend build includes third-party notices at `/third-party-licenses.md`. The program is offered without warranty as described in the license.

## QiWuLab Mice 2.1.0 版本说明

2026 年 12 月 16 日，2.1.0 版将鼠尾鉴定画板纳入正式版。支持从小鼠列表跨品系选鼠、排列上样顺序、选择多个检测项、拖放或粘贴胶图、局部切割、旋转标注、泳道调整和人工快捷判读。按品系归档到原鉴定批次，保存来源图、索引和切片，仅更新本次已判读的结果。原批次及旧草稿在界面中保留查阅，旧草稿不自动转换。

修复单只和批量设置状态时手输文字失效、仍保存先前预设的问题。支持复用最近登记的自定义名称，保留现有去留确认、权限校验和记录历史。本次更新包括配套的前端、后端、测试、构建脚本、使用与升级说明。支持从 2.0.x 业务备份恢复时补建画板表，已有画板引用却缺失画板表的备份会被拒绝。

## 2.0.1 版本说明

2026 年 12 月 16 日，2.0.1 版更新了两项功能。按实际耳标数量核对整窝和清单剪尾记录，保留已编号个体并同步剩余只数和繁育记录。小鼠列表支持批量设置状态，沿用单只登记的权限校验和历史记录。原鉴定画板和鉴定批次流程保持不变。

## 2.0.0 基础版本说明

本版本于 2026 年 12 月 16 日在已有的课题组小鼠管理系统代码基础上修改，沿用原项目的 GNU Affero General Public License 第 3 版。原许可证全文保存在 [LICENSE](LICENSE)。本版本按该许可提供，不附带任何明示或默示的担保。软件品牌的变化不改变原有代码的权利归属。

本次修改涉及产品名称与标识、初始场地设置、独立运行目录、示例数据生成、标准 Excel 建档、账号初始化、前端导入页面、对应源码下载和部署文件。示例人名、账号、邮件地址、小鼠档案、基因标记和鉴定结果均为虚构，仅供软件演示。

登录页的“对应源码”链接提供本版本的可修改源文件、依赖锁文件、构建脚本和部署说明。源码归档位于 `source/QiWuLab-Mice-source.zip`，独立于运行数据。修改程序后请更新版本说明、审阅 `scripts/source-files.txt`，在全新构建目录中重新生成源码包并核对下载内容。勿将客户数据、密钥或客户配置加入清单。

前端构建中的第三方许可记录位于 `frontend/dist/third-party-licenses.md`，可通过部署站点的 `/third-party-licenses.md` 查看。相关依赖保留各自的许可条款。环境准备和重建步骤见 [README.md](README.md)。

本交付包不包含独占许可、闭源再授权或原项目品牌授权。正式对外提供产品前，请确认原始代码、品牌、依赖及分发方式对应的授权。
