# 榆桥科学馆字幕展台

晨班编辑使用水循环资料卡准备讲解。校样员确认屏幕上会出现的确切行文，发行员交给现场一份固定字幕包。现场员逐句换画，晚班凭交班号查询实际展示顺序及每条字幕的资料卡出处。

## 运行

使用 Python 3.11 标准库。以下命令在项目根目录执行。初始化只补缺，重复运行会保留馆员修改过的稿件、发行和交班。

```sh
python3 -B initialize.py --data var
python3 -B check_project.py
python3 -B initialize.py --demo
```

演示在临时目录启动三个本机服务，实际经过冻结、排版、签发、下载、实收、开场、换句和签存。运行失败会以非零状态退出。

浏览器使用时，在三个终端分别执行以下命令。数据目录包含内容库、展台库、设备库和馆务库。

```sh
python3 -B app.py content --data var --port 8011
python3 -B app.py station --data var --port 8012
python3 -B app.py desk --data var --port 8013
```

服务只监听本机。馆务默认读取 8011 的发行归档和 8012 的展台，可用 `--archive-url` 和 `--station-url` 指定。展台号默认为 `screen-1`，各展台实例使用各自的数据目录。

## 水循环晨班

1. 打开 `http://127.0.0.1:8011/`。在稿件页以页面行序录入段号、正文和资料卡出处，保存或直接冻结当前表单。冻稿后仍可编辑原稿。每次打开编辑器会在当前段落后提供三个空白表单行。
2. 在冻稿页按四列三行生成校样。`p20` 排为「水汽升起」「后」「遇冷」，`p10` 排为「云滴汇成」「雨」，空段予以过滤。确认行文和出处后批准。
3. 发行页按已批准校样号签发，下载封存 JSON 文件。以后按原发行号可下载相同文件。
4. 在 `http://127.0.0.1:8012/` 上传该文件。相同包重复上传会返回原实收；同发行号异文会拒收。页面提供各实收下的字幕选择与设备现画。
5. 在 `http://127.0.0.1:8013/` 为 `screen-1` 开一个展次，然后从展台逐句换画。连续展示相同字幕会得到不同的实显序号。
6. 返回馆务的展次页并刷新，核对开场后已确认的实显。签存后保留交班号，晚班可在馆务首页查领。后续展次和服务重启均不会改变旧交班。

## 读写约定

浏览器表单使用 UTF-8。页面路由发送 `Accept: application/json` 可取得结构化结果或错误。档案下载和展台设备读面始终返回 JSON。

| 职责 | 浏览器及 HTTP 入口 |
| --- | --- |
| 稿件 | `GET /source?script_id=water`，`POST /source/save`，`POST /source/freeze`，`GET /source/revision?revision_id=1`。提交包含 `script_id` 及按同一顺序重复的 `paragraph_id`、`text`、`source` 字段。 |
| 校样 | `POST /proof/create` 传 `revision_id`、`columns`、`max_lines`，`GET /proof?proof_id=1`，`POST /proof/approve` 传 `proof_id`。 |
| 发行 | `GET /release?proof_id=1`，`POST /release/publish` 传 `proof_id`，`GET /release/package?release_id=R1`。 |
| 展台 | `GET /station`，`POST /station/upload` 接受文件字段 `package` 或 `application/json` 包正文，`POST /station/display` 传 `receipt_id` 与 `caption_id`。`GET /api/current?station_id=screen-1` 读设备现画，`GET /api/confirmed?station_id=screen-1` 读确认快照。 |
| 馆务 | `POST /desk/open` 传 `station_id` 与 `label`，`GET /desk/session?session_id=1`，`POST /desk/sign` 传 `session_id`，`GET /desk/handover?handover_id=1`。 |

排版以 Unicode 码点计列。显式 CRLF、CR 和 LF 各产生一次换行，空格、空行及末尾换行保留。仅含换行或正文为空的段落不产生可播字幕。展屏尺寸须为正整数。超屏和全空校样可查看诊断，不能批准或签发。包摘要用于检测内容损坏。

未知编号返回 404，输入不合法或包损坏返回 400，状态冲突返回 409。设备明确拒绝返回 409，设备失答返回 504。设备每次接受换画都会更新当前画面与序号，展台仅登记设备成功返回的实显。馆务开场时记住确认上界，签存时按一次确认快照取界并保留所有范围内的实显。序号可有缺口。空展次不能签存，展台或发行归档无法核对时页面反馈取数失败，展次保持待签。已签交班可在两处上游离线时查领。
