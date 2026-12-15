<h1 align="center" >Packer Fuzzer</h1>

<h3 align="center" >一款针对Webpack等前端打包工具所构造的网站进行快速、高效安全检测的扫描工具</h3>

 <p align="center">
    <a href="https://github.com/rtcatc/Packer-Fuzzer"><img alt="Packer-Fuzzer" src="https://img.shields.io/badge/python-3.10%2B-blueviolet"></a>
    <a href="https://github.com/rtcatc/Packer-Fuzzer"><img alt="Packer-Fuzzer" src="https://img.shields.io/badge/Version-2.0.1-red"></a>
    <a href="https://github.com/rtcatc/Packer-Fuzzer"><img alt="Packer-Fuzzer" src="https://img.shields.io/badge/LICENSE-GPL-ff69b4"></a>
    <a href="https://github.com/rtcatc/Packer-Fuzzer"><img alt="Packer-Fuzzer" src="https://img.shields.io/github/stars/rtcatc/Packer-Fuzzer.svg"></a>
    <a href="https://github.com/rtcatc/Packer-Fuzzer"><img alt="Packer-Fuzzer" src="https://img.shields.io/badge/Packer-Fuzzer-green"></a>
    <h5 align="center">由Poc-Sir、KpLi0rn、Liucy、RachesseHS、Lupin-III荣誉出品</h5>
    <h5 align="center" ><a href="doc/kiwi/README.en.md">Click here for the English version</a></h5>
 </p>


 <p align="center">
    <img src="doc/kiwi/demo-terminal.png" alt="Packer Fuzzer 终端界面" width="82%">
 </p>



##  👮🏻‍♀️ 免责声明

由于传播、利用Packer Fuzzer工具（下简称本工具）提供的检测功能而造成的**任何直接或者间接的后果及损失**，均由使用者本人负责，Packer Fuzzer开发团队（下简称本团队）**不为此承担任何责任**。

本工具会根据使用者检测结果**自动生成**扫描结果报告，本报告内容及其他衍生内容均**不能代表**本团队的立场及观点。

请在使用本工具时遵循使用者以及目标系统所在国当地的**相关法律法规**，一切**未授权测试均是不被允许的**。若出现相关违法行为，我们将**保留追究**您法律责任的权利，并**全力配合**相关机构展开调查。



## 🏝 介是个嘛

随着WEB前端打包工具的流行，您在日常渗透测试、安全服务中是否遇到越来越多以`Webpack打包器`为代表的网站？这类打包器会将整站的API和API参数打包在一起供Web集中调用，这也便于我们快速发现网站的功能和API清单，但往往这些打包器所生成的JS文件数量异常之多并且总JS代码量异常庞大（多达上万行），这给我们的手工测试带来了极大的不便，Packer Fuzzer软件应运而生。

本工具支持自动模糊提取对应目标站点的API以及API对应的参数内容，并支持对：未授权访问、敏感信息泄露、CORS、SQL注入、水平越权、弱口令、任意文件上传七大漏洞进行模糊高效的快速检测。在扫描结束之后，本工具还支持自动生成扫描报告，您可以选择便于分析的HTML版本以及较为正规的doc、pdf、txt版本。

而且您完全不用担心因为国际化带来的语言问题，本工具附带五大主流语言语言包（包括报告模板）：简体中文、法语、西班牙语、英语、日语（根据翻译准确度排序），由我们非常~~不~~专业的团队翻译。

> 注：规则以 Webpack 打包器为主，同时支持 Vite / Rollup 构建产物的分片与接口提取（见“工作原理”），其他打包器的规则将陆续完善。



## ✨ 版本 2.0 的主要变化

- **API 与参数提取**：新增基于 JavaScript 语法树（tree-sitter）的提取器，可还原请求方法、URL 与参数名；未安装 tree-sitter 或文件无法解析时，自动回退到原有的正则流程；
- **分片 JS 还原**：分片 URL 表达式由内置的纯 Python 求值器解析，不再依赖 NodeJS / node_vm2，也不会执行目标站点的任何代码；新增对 webpack 5（含未压缩版本）以及 Vite / Rollup 分片的识别；
- **候选 URL 收敛**：先以少量探测请求确认站点根 / 页面目录与 BaseDir 的组合，仅对真正有响应的组合展开全部候选，显著减少无效请求；
- **敏感信息规则**：按值的格式、键名与校验后的值识别密钥，降低误报；
- **安全的默认行为**：疑似删除 / 清除类接口默认只提取与解析参数，不发送任何请求（可用 `--unsafe` 关闭保护）；
- **扫描控制**：新增 `--threads`、`--timeout`、`--delay`，默认值可写入 `config.ini`；
- **批量与导入**：新增 `--url-file` 批量扫描，`--request-file` 读取 Burp 等工具保存的原始请求（URL、Cookie 与请求头）；
- **报告**：HTML 与 Word 报告模板全面修订（版本号、日期、统计与耗时、非 JSON 响应、超长内容的处理），五种语言保持一致；
- **兼容性**：支持 Python 3.11 至 3.13，以及 python-docx 0.8.11 至 1.x；新增自动化测试套件与被动检查工具。



## 🖼 界面与报告

终端界面见文首截图。扫描结束后会按`-r`参数生成报告，下图为对本地靶站（`tests/fixtures`）进行高级版扫描后生成的 HTML 报告与 Word 报告（封面、摘要与安全建议页）：

 <p align="center">
    <img src="doc/kiwi/demo-report.png" alt="HTML 报告" width="88%">
 </p>

 <p align="center">
    <img src="doc/kiwi/demo-word.png" alt="Word 报告" width="88%">
 </p>



## 🎸 安装环境

1. 本工具使用Python3语言开发，推荐使用`Python 3.10`及以上版本（测试覆盖 3.11、3.12、3.13），在运行本工具之前请确保您装有`Python3`软件及`pip3`软件。若您未安装相关环境，可通过如下指引安装：[https://www.runoob.com/python3/python3-install.html](https://www.runoob.com/python3/python3-install.html)

   MacOS用户可使用如下命令快速安装：

   ```bash
   brew install python3 #会自动安装pip3
   ```

   Ubuntu用户可使用如下命令快速安装：

   ```bash
   sudo apt-get install -y python3 && sudo apt install -y python3-pip
   ```

   CentOS用户可使用如下命令快速安装：

   ```bash
   sudo yum -y install epel-release && sudo yum install python3 && yum install -y python3-setuptools && easy_install pip
   ```

2. 请使用如下命令一键安装本工具所需要的Python运行库（不再需要NodeJS：分片URL表达式由内置的纯Python求值器解析，不会执行目标站点的任何代码）：

   ```bash
   pip3 install -r requirements.txt
   ```

   其中`tree-sitter`与`tree-sitter-javascript`为可选依赖（需要 Python 3.10 及以上），用于语法树提取；安装失败或不安装时，本工具会自动使用正则流程。

## 🧬 工作原理

### API 与参数的提取

安装了`tree-sitter`（见`requirements.txt`，可选）后，本工具会用 JavaScript 语法树分析每个 JS 文件，而不仅依赖正则：

- 还原`get / post / put / delete / patch / request / fetch / $.ajax / xhr.open`调用以及`{url, method, data, params}`配置对象的**请求方法、URL 与参数名**；
- 折叠字符串拼接、模板字符串、`.concat()`与文件内的常量（例如`baseUrl + "/api/x"`得到`/api/x`）；
- 同样适用于 Vite / Rollup / esbuild 构建产物（`import()`、`__vite__mapDeps`）和未压缩的 webpack 5 加载器；
- 文件无法解析，或未安装`tree-sitter`时，自动回退到原有的正则流程；环境变量`PACKER_FUZZER_NO_AST=1`可强制关闭语法树分析。

### 候选 URL 的收敛

提取出的 API 路径需要与“站点根 / 页面目录 × 基础目录（baseURL）”的各种猜测组合。为避免对每个组合都发请求（其中绝大多数返回 404），本工具：

- 为每个候选记录证据来源，可信度依次为：语法树读到的调用、拼接得到的地址、正则命中、路径形字符串；
- 使用可信度最高的少量路径，对每一个“站点根 / 页面目录 × 基础目录”的猜测发送`GET`探测（`config.ini`中的`[scan] base_probe_samples`，默认 6，设为 0 关闭），只对真正有响应的猜测展开全部候选；页面目录同样会被探测，因为挂在子目录下的单页应用，其接口常常就在该目录中；没有证据时不做任何假设；
- 当全部返回 404、全部返回 401、被 SPA 首页兜底，或探测被关闭时，不丢弃任何猜测，行为与此功能出现之前一致。

### 敏感操作接口的保护

路径最后两段中包含删除、清除类词汇（`del`、`delete`、`remove`、`drop`、`clear`、`purge`、`truncate`等，按单词匹配，`delivery`、`dropDown`不会被误判）的接口，会被列入报告并解析参数，但默认**不发送任何请求**，也不参与未授权访问、越权、弱口令、SQL 注入等检测，以避免误删数据。需要检测时使用`--unsafe`，或在`config.ini`中设置`[scan] destructive_protection = off`；`destructive_words`可追加自定义词汇。

### 敏感信息的识别

信息泄露（`INFO`）规则按“值的格式”（阿里云`LTAI`、`AKIA`、`AKID`、`AIza`、GitHub 令牌、JWT、私钥正文、Webhook、URL 中的凭据等）以及“键名 + 校验后的值”识别，不会把代码片段、界面文案或样式类名当作敏感信息。



## 🦁 参数介绍

您可以使用`python3 PackerFuzzer.py [options]`命令来运行本工具，`options`内容表述如下：

- -h（--help）

  帮助命令，无需附加参数，查看本工具支持的全部参数及其对应简介；

- -u（--url）

  要扫描的网站网址路径，为必填选项，例如：`-u https://demo.poc-sir.com`；

- -c（--cookie）

  附加cookies内容，可为空，若填写则将全局传入，例如：`-c "POC=666;SIR=233"`；

- -d（--head)

  附加HTTP头部内容，可为空，若填写则将全局传入，默认为`Cache-Control:no-cache`，例如：`-d "Token:3VHJ32HF0"`；

- -l（--lang）

  语言选项，当为空时自动选择系统对应语言选项，若无对应语言包则自动切换至英文界面。可供选择的语言包有：简体中文(zh)、法语(fr)、西班牙语(es)、英语(en)、日语(ja)，例如：`-l zh`；

- -t（--type）

  分为基础版和高级版，当为空时默认使用基础版。高级版将会对所有API进行重新扫描并模糊提取API对应的参数，并进行：SQL注入漏洞、水平越权漏洞、弱口令漏洞、任意文件上传漏洞的检测。可使用`adv`选项进入高级版，例如：`-t adv`；

- -p（--proxy）

  全局代理，可为空，若填写则全局使用代理IP，例如：`-p https://hack.cool:8080`；

- -j（--js）

  附加JS文件，可为空，当您认为还有其他JS文件需要本工具分析时，可使用此选项，例如：`-j https://demo.poc-sir.com/js/index.js,https://demo.poc-sir.com/js/vue.js`；

- -b（--base）

  指定API中间部分（例如某API为：https://demo.poc-sir.com/v1_api/login 时，则其basedir为：v1_api），可为空，当您认为本工具自动提取的basedir不准确时，可使用此选项，例如：`-b v1_api`；

- -r（--report）

  指定生成的报告格式，当为空时默认生成HTML和DOC格式的报告。可供选择的报告格式有：html、doc、pdf、txt，例如：`-r html,pdf`；

- -e（--ext）

  是否开启扩展插件选项，本工具支持用户自我编写插件并存入`ext`目录（如何编写请参考对应目录下`demo.py`文件）。默认为关闭状态，当用户使用`on`命令开启时，本工具将会自动执行对应目录下的插件，例如：`-e on`；

- -f（--flag）

  SSL连接安全选项，当为空时默认关闭状态，在此状态下将会阻止一切不安全的连接。若您希望忽略SSL安全状态，您可使用`1`命令开启，将会忽略一切证书错误，例如：`-f 1`；

- -s（--silent）

  静默选项，一旦开启则一切询问YES或NO的操作都将自动设置为YES，并且参数后的内容便是本次扫描报告的名称（自定义报告名），可用于无人值守、批量操作、插件调用等模式，例如：`-s Scan_Task_777`。

- --st（--sendtype）

  请求方式选项，目前本选项支持POST和GET参数，一旦开启则将会使用对应的请求方式扫描所有的API，若不开启将会通过HTTP状态码来进行智能请求。

- --ct（--contenttype）

  Content-Type选项，可通过此选项自定义扫描时的HTTP请求头中的Content-Type参数内容，若不开启将会通过HTTP状态码来进行智能请求。

- --pd（--postdata）

  POST内容选项，可通过此选项自定义扫描时的POST请求内容(所有的扫描都将会使用此内容，仅对POST场景有效)，若不开启将会通过HTTP状态码来进行智能请求。

- --ah（--apihost）

  Api域名选项，可通过此选项自定义扫描时所有的API请求域名，例如：api部分(从JS中提取到的API路径)为`/v1/info`，扫描的url(-u --url参数传入内容，扫描的网页)为`http://exp.com/`，当apihost参数传入`https://pocsir.com:777/`则此时的API为`https://pocsir.com:777/v1/info`而不是`http://exp.com/v1/info`，用于api与前端不同域名或服务器等场景。

- --fe（--fileext）

  Api扩展名选项，可通过此选项对所有API都添加特定的扩展名，以便应对在提取API时出现扩展名提取缺失的情况，例如：当提取到的API为`https://pocsir.com:777/v1/info`时，传入`--fe .json`则工具将会自动将API转化成`https://pocsir.com:777/v1/info.json`进行扫描及检测。

- --th（--threads）

  所有线程池的并发请求数上限，只会限制、不会放大各模块原有的并发数（默认每个模块 20 个）。目标有限速时可降低该值，例如：`--threads 1`；也可在`config.ini`的`[scan] threads`中设置默认值，命令行优先；

- --to（--timeout）

  统一的请求超时时间（秒），覆盖各模块的默认值（接口 6 秒、脚本 20 秒），例如：`--timeout 15`；默认值可在`[scan] timeout`中设置；

- --delay

  每个请求发出之前的等待时间（秒）。与`--threads 1`同时使用时，相当于每隔 N 秒发送一个请求，例如：`--threads 1 --delay 0.5`；默认值可在`[scan] delay`中设置；

- --unsafe

  同时向疑似删除 / 清除类的接口发送请求。默认情况下这些接口只会被列入报告并解析参数，不会被请求。**仅在获得授权、且确认检测不会造成数据损失时使用**；

- --uf（--url-file）

  批量扫描：文件中每行一个目标网址，空行与以`#`开头的行被忽略，重复项只保留一个。各目标依次扫描，某个目标无法访问不会中断其余目标（任一目标无法访问时退出码为 2）；与`-s`同时使用时，每个目标的报告名为`名称_序号`，例如：`--url-file urls.txt -s batch`；

- --rf（--request-file）

  读取 Burp Suite 等工具保存的原始 HTTP 请求，自动取得目标网址（由请求行与`Host`组成，协议依据`Origin` / `Referer`判断，没有时`Host`带`:443`为 https，否则为 http）、`Cookie`（多个`Cookie`头会合并）以及其余请求头（`Authorization`、`User-Agent`、自定义头等，会随每个请求发送）。`Host`、`Content-Length`、`Content-Type`、`Connection`、`Accept-Encoding`等由工具自行决定的头会被忽略，请求体不使用；命令行中显式给出的`-u`、`-c`优先于文件内容，例如：`--request-file req.txt -t adv`。



## ⚙️ 配置文件

`config.ini`中的列表以英文逗号分隔，以`#`开头的整行为注释。主要内容如下（完整说明见文件内注释，`tests/test_config.py`会校验该文件）：

| 段 | 键 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `[scan]` | `base_probe_samples` | `6` | 候选 URL 收敛时，每个“站点根 / 页面目录 × BaseDir”的猜测所发送的探测数量，`0`表示关闭收敛并展开全部 |
| `[scan]` | `exit_ip_lookup` | `on` | 是否向第三方服务查询出口 IP（用于报告中的“扫描 IP”）；`off`时不查询，报告显示`127.0.0.1` |
| `[scan]` | `threads` / `timeout` / `delay` | `0` | 并发上限、请求超时（秒）与请求间隔（秒）的默认值；`0`表示使用各模块自带的值，命令行参数优先 |
| `[scan]` | `destructive_protection` | `on` | 是否启用敏感操作接口保护（见上文），`--unsafe`可临时关闭 |
| `[scan]` | `destructive_words` | `shanchu,qingkong` | 追加的敏感操作词汇，按单词匹配接口路径最后两段 |
| `[recover]` | `brute_force_range` | `500` | 分片加载器未给出名称时，围绕已知的`<编号>.<哈希>.js`尝试的编号范围 |
| `[recover]` | `probe_range` | `1000` | 加载器表达式没有任何编号列表时尝试的编号范围 |
| `[recover]` | `max_static_refs` | `1500` | 每次扫描最多获取的、以字符串形式出现的分片文件数量（Vite / Rollup） |
| `[report]` | `word_max_cell_lines` / `word_max_cell_chars` | `40` / `2500` | Word 报告中单个单元格的请求 / 响应最多保留的行数与字符数，超出部分被截断并注明（HTML 报告保留全部内容） |
| `[blacklist]` | `filename` / `domain` | 内置列表 | 不下载的脚本：文件名包含，或域名包含列表中的任一项（第三方库、统计与地图 SDK 等） |
| `[blacklist]` | `apiExts` / `staticExts` | 内置列表 | 含有这些字符或后缀的候选被丢弃；以这些后缀结尾的候选视为静态文件，不是接口 |
| `[vulnTest]` | `resultFilter` / `unauth_not_sure` / `login` | 内置列表 | 判断未授权访问是否成立、是否存疑，以及弱口令是否登录成功所使用的响应关键字 |
| `[infoTest]` | `info` / `infoFilter` | 内置列表 | 敏感键名及其含义；需要忽略的占位值 |
| `[FuzzerParam]` | `param` / `default` | 内置列表 | 不当作请求参数的词；默认值取数字的参数名 |
| `[vuln]` | `passwordtest_list` 等 | 内置列表 | 弱口令检测使用的登录接口名、账号字段与密码字段，以及文件上传检测使用的接口名与成功 / 失败关键字 |

此外，环境变量`PACKER_FUZZER_WORKDIR`可改变报告、日志与缓存的输出目录（默认为项目目录），`PACKER_FUZZER_OFFLINE=1`跳过出口 IP 查询，`PACKER_FUZZER_NO_AST=1`关闭语法树分析。



## 🎯 使用技巧

- 当您遇到假卡死或者扫描器因为意外的错误而被中断时，您无需过于担心。您可以直接在tmp目录下找到对应缓存文件夹内的以`.db`结尾的Sqlite数据库文件，当您打开之后您可以看见对应项目的所有实时结果均保存在此数据库内，您可以直接通过缓存数据库分析当前的扫描结果；
- 我们推荐您通过自定义`baseurl`的方式来提高API拼接成功率，减少发包次数。找寻`baseurl`并不难，您只需要在对应目标站点中触发任何一个API并稍加观察缺失部分即可快速寻找到；
- 我们不推荐您在较大、较复杂的站点中使用本工具的高级模式，因为在一些情况下高级模式会耗费异常大量的时间去不停地在后台做正则匹配，从而使本工具陷入假卡死的状态；
- 当您遇到A站点的API均在B站点时：您可以直接使用本工具的`--ah（--apihost）`命令来自定义API服务器地址；
- 目标有限速、或出现“才发出报文就超时”的情况时，可降低并发、放宽超时并增加间隔，例如：`--threads 1 --timeout 20 --delay 0.5`；
- 目标使用自签名、已过期或域名不符的证书时，可添加`-f 1`忽略证书校验后重试；
- 有一批目标需要依次扫描时，可使用`--url-file`；已经在 Burp 等工具中抓到带有登录状态的请求时，可使用`--request-file`一次性导入 URL、Cookie 与请求头；
- 只想确认“JS 抓取、分片还原、API 与参数提取”是否正常、不希望对目标做任何检测时，可使用被动检查工具（见下文“开发与测试”）；
- 当您遇到在Windows环境下无法创建、读取数据库时，您可以右键点击`使用管理员身份运行`。当您在Linux/Mac下时请也注意权限问题，推荐使用`sudo`命令。



## 🧪 开发与测试

```bash
pip3 install -r requirements-dev.txt
python3 -m pytest tests -q
```

测试套件只会扫描`tests/fixtures/webpack_site.py`启动的、绑定在`127.0.0.1`的本地靶站（包含 webpack 与 Vite 页面、含恶意内容的响应、纯文本与较长响应、自签名证书等场景），所有产物写入临时目录。未安装`tree-sitter`时，依赖语法树的测试会被跳过。

`tools/passive_check.py`用于批量确认“JS 抓取、分片还原、API 提取、参数提取”在一批站点上是否正常，且不做任何漏洞检测：

```bash
python3 tools/passive_check.py --history ~/old_commands.txt --allow-script-hosts --out result.json
```

- 输入文件每行是一个网址，或一条历史的`PackerFuzzer.py ...`命令（仅读取`-u`与`-j`，`-c`、`-d`、`-h`中的凭据一律忽略、不会被发送）；
- 只发送`GET`请求，只访问目标站点本身（加`--allow-script-hosts`后才允许从其他域名下载`*.js`），每个站点有请求数上限（`--max-requests`，默认 400）；
- 不会探测发现的 API，也不会按编号猜测分片；若命令中带有`-j`列表，则把它作为页面真实加载的分片，输出还原召回率。

请仅对自己拥有或已获得授权的目标进行测试。



## 📝 意见交流

您可以直接在Github仓库中提交ISSUE：[https://github.com/rtcatc/Packer-Fuzzer/issues](https://github.com/rtcatc/Packer-Fuzzer/issues)

如果您认为具体目标不宜直接公开，您可以给我们发送邮件：admin[at]hackinn.com

在提交时，为了便于我们判断，请附上`logs`目录中对应的日志文件，谢谢您的配合！



## 🍻 贡献名单

 <p>
    <a href="https://github.com/rtcatc"><img alt="Poc Sir" src="https://avatars1.githubusercontent.com/u/15169833?s=64&v=4">&nbsp;Poc Sir</a>
   &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;
    <a href="https://github.com/KpLi0rn"><img alt="KpLi0rn" src="https://avatars2.githubusercontent.com/u/44540341?s=64&v=4">&nbsp;KpLi0rn</a>
   &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;
    <a href="https://github.com/Liucyer"><img alt="Liucy" src="https://avatars3.githubusercontent.com/u/33159179?s=64&v=4">&nbsp;Liucy</a>
   &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;
    <a href="https://github.com/RachesseHS"><img alt="RachesseHS" src="https://avatars1.githubusercontent.com/u/38565929?s=64&v=4">&nbsp;RachesseHS</a>
 </p>



## 👑 更新记录

- v1.0 2020/09/30

  1. 开天辟地，懂的自然懂.

- v1.1 2020/11/21

  1. 修复了一些Windows系统下的兼容性问题;

  2. 改进了全局证书校验忽略的部分;

  3. 修复了多处可能会导致扫描器产生严重错误的bug.

- v1.2 2021/01/21

  1. 增加前端打包器识别功能和资产树显示功能;

  2. 优化了异步提取规则并新增了两类API识别规则;

  3. 修复了报告及数据库无法正确生成的bug;

  4. 增加了静默模式，便于批量测试或多平台联动;

  5. 紧急修复了一个可能会导致任意命令执行的漏洞。

- v1.3 2021/04/23

  1. 修复了若干可能导致检测异常的Bug;

  2. 将PyExecJS替换为相对安全的node_vm2;

  3. 优化了终端显示界面，增加了新的交互提示;

  4. 优化了BaseDir的处理模式，使其更加人性化。

- v1.4 2022/06/19

  1. 修复了若干会导致扫描器异常运行的Bug;

  2. 移除废弃的python扩展内容;

  3. 优化了HTML报告，现可显示API返回内容长度，并可进行排序;

  4. 添加了POST和GET请求切换机制；

  5. 添加了Content-Type请求头的自定义功能;

  6. 添加了POST请求时的数据内容自定义功能;

  7. 添加了自定义Api服务器地址的功能。

- v2.0.0 2026/12/15

  1. 新增基于 JavaScript 语法树（tree-sitter）的 API 与参数提取，未安装或文件无法解析时自动回退到正则流程;

  2. 分片 URL 表达式改由内置的纯 Python 求值器解析，移除 NodeJS / node_vm2 依赖；新增 webpack 5 与 Vite / Rollup 分片的识别;

  3. 新增候选 URL 收敛：按证据来源分级，并以少量探测确认 BaseDir，减少无效请求;

  4. 重写敏感信息规则，按值的格式与键名识别并校验，降低误报;

  5. 新增`--threads`、`--timeout`、`--delay`，并支持在`config.ini`中设置默认值;

  6. 新增`--url-file`批量扫描与`--request-file`导入原始请求;

  7. 疑似删除 / 清除类接口默认仅解析、不发送请求，新增`--unsafe`;

  8. HTML 报告：修复多类漏洞同时出现时无法生成报告的问题，各部分独立生成，修正漏洞饼图、版本号与摘要区排版;

  9. Word 报告：更新模板的日期、版本、版权年份与文档属性，统一漏洞统计与耗时，修复 SQL 注入条目、非 JSON 响应导致详情中断、上传漏洞建议重复等问题，并对超长内容截断;

  10. 修复若干问题：自签名 / 过期证书给出明确提示、出口 IP 查询增加缓存与超时、数据库查询为空时的异常、路径含特殊字符时的写入错误、分片名称提取错误、`options`对象下标访问、python-docx 1.x 的兼容性;

  11. 新增`tests/`自动化测试套件（含本地靶站）与被动检查工具`tools/passive_check.py`，支持 Python 3.11 至 3.13;

  12. 版本号与版权年份统一由`lib/common/about.py`管理。

- v2.0.1 2026/12/15

  1. 重新制作 README 中的终端界面截图：等宽字体与全角字符按字符网格对齐，加大字号并精简为一屏;

  2. 修复控制台“共发现 N 个安全漏洞”一行在英文、法文、西班牙文下由片段拼接造成的语句错误，改为完整的多语言句子;

  3. 修正英文、法文、西班牙文中“异步 JS 文件提取成功”提示的直译问题。
