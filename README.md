# SpireChoiceDelta — 局外选择胜率预览

SpireChoiceDelta 是 [SpireAdvisor](https://github.com/YuuLuo/spire-advisor) 的独立附加模组，为《杀戮尖塔 2》的局外选项显示预测胜率或胜率变化。

模组复用 SpireAdvisor 已启动的本地推理服务和当前角色模型，构造选项效果后的局面副本进行比较。需要同时安装并启用 SpireAdvisor。

当前版本：**0.2.24**。

## AI 创建声明

本附加模组（SpireChoiceDelta）由 **AI（OpenAI Codex）** 根据发布者提出的需求创建和迭代，代码与说明主要由 AI 生成。创意工坊封面由 AI 生成，预览图库使用发布者提供的游戏实机截图。

本声明针对 SpireChoiceDelta 附加项目；上游 SpireAdvisor、SpireNet 的来源与许可见文末及 [THIRD-PARTY-NOTICES.txt](THIRD-PARTY-NOTICES.txt)。

## 功能

- 比较选牌、商店、火堆、路线及已支持事件的局外选择。
- 显示相对统一基线的胜率变化，或选择后的预测胜率。
- 可显示计算方式：抽样、平均、最优、直算、叠加，以及部分结果。
- 对指定升级、删牌和附魔比较合法目标；对随机结果按候选概率枚举或抽样。
- 药水按原有与新获得药水的整栏组合评估。
- 支持配置抽样数量、显示方式和快捷键；商店重算期间保留已有数值。

完整更新记录和支持范围见 [README.txt](README.txt)，既有验证记录见 [VALIDATION.txt](VALIDATION.txt)。

## 安装

当前验证环境是 Windows、Slay the Spire 2 `v0.114.0` 和 SpireAdvisor `v1.7.3`。模组清单声明的最低 SpireAdvisor 版本为 `1.7.3`；其他组合需要自行验证兼容性。

1. 先安装并确认 SpireAdvisor 能正常返回推理结果。
2. 从本仓库 **Releases** 下载 `SpireChoiceDelta-v0.2.24.zip`。
3. 将压缩包里的 `SpireChoiceDelta` 文件夹放入游戏的 `mods` 目录，与 `SpireAdvisor` 并列。
4. 启用两个模组并重启游戏。升级时保留已有的 `SpireChoiceDelta.config.json`。

安装包不包含游戏 DLL、SpireAdvisor DLL、Python 运行时或模型权重。SpireAdvisor 的运行环境与模型由其自身管理。

## 使用

| 默认快捷键 | 功能 |
| --- | --- |
| `F3` | 显示或隐藏选项胜率 |
| `Shift+F3` | 打开或关闭详情 |
| `F11` | 打开或关闭设置 |

快捷键可以修改。启用 BaseLib 时，还可在游戏的「模组配置 → SpireChoiceDelta」调整设置；没有 BaseLib 也可以使用 F11 设置。

抽样数量默认 `16`，范围 `1–256`。提高数量会增加计算量；在时间预算内没有算完的结果仍会标为部分结果。

## 怎样理解胜率

原 AI 的金框表示策略推荐；本模组的粗蓝框表示已评选项中的最高估计。两种排序可能不同。

详情中两个顶部数值使用不同输入：

| 名称 | 含义 |
| --- | --- |
| 当前 AI 胜率 | 原 AI 对真实当前界面的预测 |
| 当前胜率 | 本模组保持已有资源、移除当前选择页面后构造的统一比较基线 |

`胜率变化 = 选项后的估计胜率 − 统一比较基线`，单位是百分点。它不保证等于实际点击前后原 AI 面板的变化，也不能直接加到原 AI 的当前胜率上。

随机奖励尚未生成时，模组按公开候选范围和概率估计；已生成的奖励卡牌可以按实际内容评估，包括尚未展开的卡牌奖励入口。模组不读取游戏随机种子来预测未来抽取结果，本地抽样不推进游戏随机数。

这些数字来自已有模型的静态估计，不是重复运行完整对局得到的实测胜率。未知效果、复杂联动和未完成计算可能没有数值或只有部分结果。

## 从源码构建

需要 .NET SDK 9、已安装的游戏及 SpireAdvisor。游戏程序集和 SpireAdvisor 程序集只作为本地编译引用。

在仓库目录执行，按实际安装位置修改 `GameDir`：

```powershell
pwsh -File .\build.ps1 -GameDir 'D:\SteamLibrary\steamapps\common\Slay the Spire 2'
```

构建脚本会在仓库的上级目录生成 `dist/SpireChoiceDelta` 和版本 ZIP。`install.ps1` 使用同一输出目录；已有安装需要传入 `-Update`，并会先备份旧版。

## 测试

Python 回归测试需要 Python 3.11 或更新版本。测试用的词表、物品目录和文本数据在本机生成，不随源码仓库上传：

```powershell
python -B tests/prepare_test_data.py --vocab 'D:\SteamLibrary\steamapps\common\Slay the Spire 2\mods\SpireAdvisor\vocab'
python -B -m unittest discover -s tests -p 'test_*.py' -q
```

`tests` 下也有 C# 检查项目。例如动作对应及显示缓存检查：

```powershell
dotnet run --project tests/comparison/comparison.csproj -c Release
dotnet run --project tests/display_state/display_state.csproj -c Release
```

引用游戏或 Godot 程序集的其他检查项目需要本地安装；部分项目仍使用开发机的默认游戏路径，换机器时需调整对应项目配置。模型冒烟检查也需要自行提供原 AI 安装目录和模型文件。

## 来源与许可

协议常量、结构约定和集成行为参考了 SpireAdvisor `v1.7.3`。相关上游 MIT 版权与许可声明保留在 [THIRD-PARTY-NOTICES.txt](THIRD-PARTY-NOTICES.txt)。

本项目尚未另行指定整体代码许可证。第三方声明仅适用于对应的上游材料；游戏、上游项目和模型分别按其各自许可获取和使用。
