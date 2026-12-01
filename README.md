# 河畔艺术节失物核领服务

艺术节值班台把外观相同的失物按件登记。认领人从目录和公告屏找到条目，在台内回答私证。交付员只在收到首次成功的实交结果时发物。下一班可查原凭据、原回执和仍在保管的实物。

## 运行

使用 Python 3.11 标准库。完整回归入口和演示入口分别为：

```text
python3 -B check_project.py
python3 -B seed.py --demo
```

回归入口由运行环境提供，发现并执行 `tests` 中的完整 unittest 套件。演示在独立临时目录启动两个真实环回 HTTP 服务，完成登记样例、提示实显、独立路径核领、实物交付和交班查询。

运行 `python3 -B seed.py` 将样例安装到项目的 `work-data/`。可用 `--data-dir` 选择项目内的其他目录。两个库各自记录安装完成，重跑保留使用中的登记、路径、画面及原回执。分别在两个终端启动服务，两边设置同一个非空 `FESTIVAL_SCREEN_KEY` 环境变量：

```text
python3 -B -m board.screen_http --db work-data/screen.sqlite3 --port 8766
python3 -B -m claims.desk_http --db work-data/desk.sqlite3 --port 8765 --screen-port 8766
```

两端只绑定 `127.0.0.1`。台内入口供本机值班流程调用。公告屏的写入入口供值班台投递，显示读取入口供现场画面和回执查询。

## 值班台 JSON 接口

POST 请求体为 JSON 对象，GET 路径中的标识按 URL 路径段编码。正常业务结果使用 HTTP 200。输入不合法返回 400，资源不存在返回 404，原号异参、重配固定路径或另号实交已交物品返回 409。错误正文为 `{"error":"错误码"}`。

| 方法及路径 | 输入和结果 |
| --- | --- |
| `POST /items` | `description`、`location`、`features`。`features` 形如 `{"A":"Star","B":"红绳","C":"M-7"}`。返回 `registered` 和独立 `item_id`。 |
| `GET /items`、`GET /items/{item_id}` | 仅返回 `item_id` 和 `description`。 |
| `POST /paths` | `item_id` 和列表 `paths`。每项形如 `{"path_id":"P-A","members":[{"item_id":"件号","feature_id":"A"}]}`。按列表顺序固定路径，成员按集合比较。完整同参复投返回原路径。 |
| `GET /items/{item_id}/paths` | 返回件号和固定路径。路径的 `members` 为本件的特征号列表。 |
| `POST /hints` | `operation_id`、`item_id`、`feature_id`。返回 `queued` 和 `hint_id`。送达排队端失答时返回 `pending` 和原提示号，可同参重试。 |
| `POST /displays` | `hint_id`。屏端提交后返回 `displayed`、件号、特征号、实显文字、整数 `sequence`、`receipt_id` 及是否首次公开该特征的 `first_for_feature`。失答返回 `pending`，可原号补查。 |
| `GET /hints/{hint_id}` | 读取本地的 `queued`、`pending` 或已确认的实显原执。 |
| `POST /display-checks` | `hint_id`。向屏端补查本次在途实显，取得原执即记下已公开事实。屏端暂缺原执时保留未决。 |
| `POST /claims` | `claim_id`、`item_id`、具名 `answers` 对象。结果为 `granted`、`denied` 或 `pending`。成立时附 `path_id` 和 `credential`。待查用原提交续办。 |
| `GET /claims/{claim_id}` | 读取原核领状态，未知号返回 `not_found`。 |
| `POST /returns` | `return_id`、`item_id`、`credential`、`shift_id`。成功结果含 `receipt`。`replayed` 为 `false` 时对应首次实交，为 `true` 时是同一次实交的原执。 |
| `GET /returns/{return_id}` | 查询原实交回执。 |
| `GET /shifts/{shift_id}` | 返回该班实交的原核领及原执，以及查账时全台的 `still_held`。样例班次为 `front`、`next`、`quiet`。 |
| `POST /hint-pairs` | `pair_id`、`item_id`、`hint_ids`。两提示属于同件、对应不同特征时固定一组，结果 `armed`；装妥待核时返回 202 和 `pending`。同参复领原组。 |
| `GET /hint-pairs/{pair_id}` | 读取该端已知组况。查询不触发出画。 |
| `POST /hint-pairs/{pair_id}/check` | 向屏端核回装妥事实与已有实显原执；仍无法核实时返回 202。 |
| 屏端 `POST /hint-pairs/{pair_id}/display` | `hint_id`。二选一，成功返回组实显原执；同参复领原执，换选返回 409。 |

## 公告屏和取证

`GET /screen` 读取当前画面。`GET /displays/{hint_id}` 查指定提示的实际原执，已知提示还没实显时返回 `pending`。当前画面更换后，原提示按号仍能查回。台屏内部写入使用 `X-Festival-Key`，首次实显消息同时带该提示的投递许可。

值班台在发出实显投递前记下未决观察。排队本身保留特征效力。待查结果只影响依赖相应特征的完整路径。已有确定路径时可成立，按固定顺序选用。已知公开会排除含该特征的路径。待查无凭据，确认公开后可用原核领号续办。已成立的路径和凭据可按号读回，后续实显不改变原资格。

答案按登记时固定的 NFC、去首尾空白、casefold、再 NFC 比较。缺答、非文本和规范化后为空的答案均视为该特征未匹配。路径的全部成员都要匹配。例如样例中只答对 B 不足以采用 P-BC，答全 B 和 C 则可以在 A 已公开时采用 P-BC。一次实交同时固定所属班次、实际序号、原核领号和所用凭据。班次查询按实际交付序读回这些事实。
