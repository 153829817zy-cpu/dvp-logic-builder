# 【EDC2.0】系统后台操作手册

**修订内容：**

| **修订人** | **修订内容** | **版本号** | **修订时间** |
| --- | --- | --- | --- |
| 王昊譞 | 创建初稿 | V0.1 | 2025/04/15 |
| 孙天宏 | 新增 DBD 构建访视日程 | V0.2 | 2025/08/07 |
| 赵岩 | 新增 DBD 构建逻辑规则、其他内容调整 | V0.3 | 2025/08/12 |
| 何尔博、王维杰、赵岩 | 内容审核、微调与修订 | V1.0 | 2025/08/12 |
| 赵岩 | 新增模板库组件相关内容 | V1.1 | 2025/10/30 |
| 赵岩 | 新增实验室检测项等优化、其他内容调整、布局优化等 | V1.2 | 2026/3/27 |

  
**CRF建库指南**

# DBD 完成项目相关配置

## 1.1试验参与者编号类字段配置

关于试验参与者编号类字段配置相关信息，您可以在【**项目配置-编辑项目-其他位置**】的【**试验参与者信息设置**】中找到。每一个新试验参与者编号录入，通常涉及到多项内容，我们可以根据项目需求自行更改。

对于试验参与者编号， 您可以通过配置五种字符{**变量(研究中心编号)，变量(试验参与者序号)，\[手动输入框\]，固定字符串，连接符号**}类型，灵活设置每个字段的具体格式，也可以根据项目需求进行其他配置。

### 1.1.1编辑编号格式

所示，进入【**项目配置-编辑项目-其他位置**】后，点击【**编辑**】选项，即可开始设置编号格式。

![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/7571c23f-6264-4545-a8e9-b2d36f6e4d41.png)

Figure 1试验参与者编号信息编辑

**如图****2**，选择【**添加内容**】。

![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/5b927b10-0796-428d-a5e9-b595ccf3244a.png)

Figure 2字段格式编辑

**如图****3**，若设置试验参与者ID的格式为【**研究中心编号-试验参与者序号****】**(编号序号长度为3，且中心连续) ，则：

*   在 SiteA 中心，试验参与者编号将从 SiteA-001 开始，后续依次为 SiteA-002、SiteA-003 ……
    
*   在 SiteB 中心，试验参与者编号将从 SiteB-001 开始，后续依次为 SiteB-002、SiteB-003 ……
    

![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/8bf62e4c-cf23-4ef6-a4ad-7ab59b7c1416.png)

Figure 3字段编辑格式演示

### 1.1.2设置重复性与唯一性校验

红字1位置可针对是否重复做出选择，红字2位置可按需选择唯一校验性。

![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/fa03615e-aeea-4157-a903-d2f16c0ee400.png)

Figure 4设置重复性与唯一性效验演示

### 1.1.3设置唯一试验参与者ID

在图中红色箭头位置选择所需字段用于设置试验参与者唯一ID。

![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/7d50990d-e0ba-4031-ab12-fed531b074bc.png)

Figure 5设置唯一试验参与者ID演示

### 1.1.4部署配置

配置完成后先部署到UAT环境，测试成功之后，再发布到PROD正式环境。

![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/df9a3f35-e070-4d79-b01c-c729818a99dd.png)

Figure 6部署配置演示

### 1.1.5面板信息设置

在创建试验参与者之前，需要配置新增试验参与者的面板信息，包括试验参与者ID和随机号等必要内容。这些信息将在每次创建新试验参与者时要求填写。同时，设置eCRF详情操作栏，以便在试验参与者创建完成后，在eCRF编辑页面中，选定的信息会显示在表单顶部，方便查看和确认。

首先在**【项目配置-编辑项目-其他设置】**中选择页面的【**面板信息设置**】。

![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/28d3cf25-9c69-40e1-9ddf-b7f60e71197a.png)

Figure 7面板信息设置1

**如图****8**，在【**面板信息设置**】中勾选出您希望呈现的内容，然后保存。

![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/28d3cf25-9c69-40e1-9ddf-b7f60e71197a.png)

Figure 8面板信息设置2

| **注意** | *   一旦试验参与者编号格式被修改并部署生效，新添加的试验参与者将采用新的编号格式生成编号,旧格式生成的编号不会受到影响。<br>    <br>*   需要选择设置其中一个字段为试验参与者唯一ID |
| --- | --- |

## 1.2试验参与者状态配置

配置试验参与者状态以配置试验参与者在临床研究中的每个生命周期。试验参与者配置相关信息位于【**项目配置-编辑项目-其他位置**】的【**试验参与者状态**】。

### 1.2.1复制组织试验参与者状态

如果在【**组件类数据标准-试验参与者状态**】已经创建审批完所需的试验参与者状态，可以使用如下方法直接复制到项目。首先在【**项目配置-编辑项目-其他位置**】的【**试验参与者状态**】页面选择【**从模板复制**】。

![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/a7a83965-f030-4171-a6d1-90d905611f7d.png)

Figure 9复制试验参与者状态演示1

第一步选择左侧已创建的试验参与者状态。第二步，在右侧确定复制的试验参与者状态然后选择【**复制**】。等待审批通过后，可以执行部署操作。

![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/986b9794-d858-433c-9640-8b6dd34e021b.png)

Figure 10复制试验参与者状态演示2

### 1.2.2创建试验参与者状态

在【**项目配置-编辑项目-其他位置**】的【**试验参与者状态**】页面先选择【**空白创建**】。

![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/a45f48a2-4be4-49d8-8512-c5844fb5f9c8.png)

Figure 11创建试验参与者状态演示1

在此页面根据项目需求，对**{试验参与者状态OID，试验参与者状态名称}**进行编辑，然后确定并提交。

![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/951a717a-ef19-4a7c-9fff-24fcde3a0b43.png)

Figure 12创建试验参与者状态演示2

### 1.2.3设置初始试验参与者状态

如所需试验参与者状态已完成审批，需要选择其一状态为试验参与者初始状态。

![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/a30c41bd-aa86-4057-b29e-aaa1852d95c0.png)

Figure 13设置初始试验参与者状态

### 1.2.4部署配置

配置完成先部署到UAT环境，测试成功之后，再发布到PROD正式环境。

![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/763eab6b-a9b5-4465-b67a-485b01d0b82e.png)

Figure 14部署配置演示

| **注意** | *   创建审批完试验参与者状态需要选择其一为初始状态 |
| --- | --- |

## 1.3审核流程配置

审核流程配置主要包含设置审核节点、定义审核规则和流程优化策略。审核流程配置相关信息位于【**项目配置-编辑项目-其他位置**】的【**审核流程**】。

### 1.3.1配置审核角色

针对配置【**试验参与者管理**】中每一个新建试验参与者表单节点的审核人员，**如图****15**，首先在【**项目配置-编辑项目-其他位置**】的【**审核流程**】页面选择【**编辑**】。

![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/5857ba63-4bfb-4473-81be-4108c2de5b76.png)

Figure 15指定审核成员演示1

在【**编辑审核节点**】找到【**角色配置**】，并在下拉栏选择负责审核的角色（可多选），然后保存。

![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/39ca234b-0f21-4e87-92ae-4d25acd654f3.png)

Figure 16指定审核成员演示2

### 1.3.2配置审核逻辑条件

针对配置【**试验参与者管理**】中每一个新建试验参与者表单节点的审核条件，首先在【**项目配置-编辑项目-其他位置**】的【**审核流程**】页面选择【**编辑**】，然后找到【**前置条件**】，并在下拉栏根据项目需求设置审核满足前置条件（可多选），然后保存。

![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/4d643364-66f8-435d-ba42-3403a050f703.png)

Figure 17配置审核流程逻辑1

前置条件配置保存完成后可以在下图中红框区域中看到。

![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/fcb3c327-8e2d-4621-8e6f-baa6a415e887.png)

Figure 18配置审核流程逻辑2

### 1.3.3部署配置

配置完成后先部署到UAT环境，测试成功之后，再发布到PROD正式环境。

![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/5857ba63-4bfb-4473-81be-4108c2de5b76.png)

Figure 19部署配置演示

| 注意 | *   审核节点可在【**工作台-组件类组织标准**】自行创建编辑<br>    <br>*   每次新部署发布，试验参与者eCRF执行新审核流程，之前已审核的表单保持不变。 |
| --- | --- |

## 1.4中心配置

中心配置涵盖中心信息设置、角色分配及中心任务编辑。通过这些配置，确保项目的高效运作和数据的安全性，从而支持研究项目的顺利实施和管理。中心配置位于【**项目配置-编辑项目-项目组织**】。

### 1.4.1添加研究中心

为项目添加所关联研究中心，首先在【**项目配置-编辑项目-项目组织**】的【**研究页面**】页面选择【**添加研究中心**】。

![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/b1fa26fa-84f7-46a3-867f-120aecce053e.png)

Figure 20添加研究中心演示1

注意【**组织名称**】选择需要提前在【**合作组织管理**】中关联合作组织，才可以在此页面【**组织名称**】下拉栏中选择。其次需要设置其组织编号，分配中心负责人并制定中心状态。

![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/9a20fd90-405e-4a5c-aad9-65db005efa5f.png)

Figure 21添加研究中心演示2

### 1.4.2删除研究中心

删除项目所关联研究中心，点击图中【**项目配置-编辑项目-项目组织**】的红框进行【**删除**】操作。

![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/907680b6-b103-4676-bc4e-f05e57850d03.png)

Figure 22删除研究中心

## 1.5用户管理

用户管理部分涉及到项目成员加入，项目角色添加，项目角色分配及权限编辑。这些功能使用户能够灵活地将新成员添加到项目中，定义和创建适合项目需求的角色，并通过精细化的权限管理，确保团队协作的顺利进行和数据的安全性，从而提升项目运作的效率和安全性。

### 1.5.1邀请项目成员

首先在【**项目配置-项目成员**】中选择【邀请成员】。![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/74a5e067-ba5b-4b82-973e-9fc9c13b48a4.png)

Figure 23邀请项目成员演示1

如选择关联组织下的人员可直接在左侧红框选择，然后配置项目角色，授权中心以及分配中心角色并确定添加。![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/afb6993c-d9b4-4896-8fa2-9ccf81db47ac.png)

Figure 24邀请项目成员演示2

如若创建新成员，可相同页面点击【**+邀请成员**】，然后输入成员信息并确认。![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/3e83bd88-e0d8-4037-8851-66c8d9e7c289.png)

Figure 25邀请项目成员演示3

# DBD 构建eCRF版本及环境

## 2.1环境管理

环境管理的核心功能，包括开发、测试和生产环境的配置与修改。通过有效的环境管理，用户可以设置和调整环境参数，确保系统稳定性；提前测试并快速解决环境中的问题，从而确保系统的可靠性和灵活性，支持项目的顺利推进，环境配置位于【**项目配置-CRF构建**】中的【**环境**】选项。

### 2.1.1创建环境

【**项目配置-CRF构建**】中选择【**环境**】选项，然后点击【**创建UAT环境**】。![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/c568e96e-8428-4d65-bb93-369f8f47f4e2.png)

Figure 26创建环境演示1

【**创建UAT环境**】中编辑所需环境内容信息，然后确定。![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/77c37d84-aa80-4ea4-8180-192d0f324bc2.png)

Figure 27创建环境演示2

## 2.2 CRF建库

### 2.2.1 CRF版本管理

#### 创建CRF版本

在【**项目配置-CRF构建**】中先点击左侧【**CRF版本**】，然后点击右侧【**创建CRF版本**】。![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/a8164b33-a6ad-4023-baf9-eea99d5165c0.png)

Figure 28创建CRF版本演示1

在图中红框中根据项目需求输入相关的CRF版本信息。![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/86173619-bbb8-49f4-8cb5-de43675e0a6f.png)

Figure 29创建CRF版本演示2

| **注**<br>**意** | *   CRF 用于标记一个研究方案的版本；<br>    <br>*   eCRF 是在 EDC2.0 系统中的用于承载试验参与者信息的数据库版本； |
| --- | --- |

#### 编辑CRF

在【**项目配置-CRF构建**】选择【**编辑**】选项，可开始进行对于CRF文件的编辑工作。![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/38ea22c2-d072-444d-a1d1-5c0c348de7ed.png)

Figure 30编辑CRF

如若对已发布的CRF版本进行编辑更改等其他操作，可以点击【**项目配置-CRF构建**】的【**另建新版本**】进行版本复制。![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/b821d017-9dc8-4c52-a244-052536f5f98b.png)

Figure 31另建新版本

### 2.2.2 CRF基本信息

【**CRF构建**】页面由几个部分所构成，我们可以在【**项目配置-CRF构建-编辑-摘要**】里看到CRF库的当前信息，也可以进行后续部署发布等操作。![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/2dfb85a8-843b-4cb2-9c8c-b66d6ec23868.png)

Figure 32 CRF基础信息页面

![图片 1](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/4b859ba7-a47d-44e3-9e4e-8f2a5f3cff3e.png)

工作区允许编辑当前库中的所有信息。在校验信息的有效性后，用户可以执行快照操作，将工作区的当前状态保存并存储在快照区。每个快照文件在发布前都可以进行操作和部署，确保信息的准确性和系统的稳定性。

#### 基本信息编辑

在【**CRF构建**】中下面【**基本信息**】黄框选择【**编辑**】。

![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/91b9701d-d543-4969-9505-d39f9e795915.png)

Figure 33基本信息编辑演示1

在图中红框中填写或更改信息，然后点击保存。![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/533f4fa1-f090-4bed-9a70-72284760d803.png)

Figure 34基本信息编辑演示2

#### 部署信息查看

在【**CRF构建**】中点击【**部署信息**】，然后查看历史部署信息。![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/3d0209b4-1faf-44ee-ad05-c40ff4c0c127.png)

Figure 35部署信息查看演示

# DBD 构建eCRF 组件库

## CRF建库组件配置

### 从模板创建新表单

##### 从表单模板创建表单

若已在【**工作台-表单模板**】中已创建并审批通过所需表单，可直接复制到CRF库中，不必要重新创建。

在【**项目配置-CRF构建-编辑-表单**】中点击【从模板复制】。

![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/e2ea20bf-5bec-440e-b4a7-f3c096c20ed1.png)

Figure 36复制表单演示1

左侧区域展示了所有已审批的表单。选择所需表单后，其字段组和字段将完整显示于中间区域。您可根据需求灵活选择表单内的字段组及字段。确认无误后，点击【复制】按钮即可完成操作。![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/c7a218a5-dff0-401f-9558-3765128af4d2.png)

Figure 37复制表单演示2

## 空白方式创建新表单

在【**项目配置-CRF构建-编辑-表单**】中点击【**空白创建**】。

![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/2a02c78b-8c86-4ce5-ad90-53f3f4caaae1.png)

Figure 38配置新表单演示1

## 表单详情页相关操作

根据项目填入所需内容从而建立表单，然后进行预览，存为模板及提交、收藏、取消收藏等操作。

![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/1570904d-55cf-4058-8cd7-9c99c20c9fab.png)

Figure 39-1表单详情页

##### 将 CRF 表单存为模板

在【**项目配置-CRF构建-编辑-表单详情页**】中点击【**存为模板**】。

![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/fae2b69b-1d4d-410a-949d-96c1291f13e3.png)

Figure 39-2存为模板

在**【自定义表单模板名称中】**可自定义表单模板的名称，点击**【确认**】后，表单模板将保存到**【表单模板】**的草稿项中，通过表单模板审批流后，可在 CRF 项目中复制使用。

![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/1e84efac-d25f-4835-ae62-508a7efc6cce.png)

Figure 39-3存为模板提醒入表单模板

| **注**<br>**意** | *   高级控件（检测项、实验室）不随表单模板进行保存 |
| --- | --- |

**将 CRF 表单收藏和取消收藏**

在【**项目配置-CRF构建-编辑-表单详情页**】中点击【**收藏**】。收藏的表单可以跨项目在【**复制表单的组件】**中被复制使用。

![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/31f49052-8693-45d8-a465-8ed1433d39a5.png)

Figure 39-4收藏表单

![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/6fb8817e-dd88-451c-b994-895520c7f3a7.png)

Figure 39-5取消收藏表单

![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/c7a218a5-dff0-401f-9558-3765128af4d2.png)

Figure 39-6 在组件中使用

## CRF库数据字典配置

##### 复制数据字典

若已在【**工作台-组件类数据标准-数据字典**】中已创建并审批通过所需数据字典，可直接复制到CRF库中，不必要重新创建。

在【**项目配置-CRF构建-编辑-数据字典**】中点击【**从模板复制**】。![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/93fd2f54-28ee-45ce-86e7-5726188e9350.png)

Figure 40复制数据字典演示1

左侧展示了所有已审批的数据字典。点击左侧的图标，可以展开详细查看每个数据字典中的数值。您可以根据项目需求选择所需的数值，最后点击【**复制**】按钮即可。

![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/dc299977-51e7-4775-bec4-ded20703e3f9.png)

Figure 41复制数据字典演示2

、

##### 配置新数据字典

在【**项目配置-CRF构建-编辑-数据字典**】中点击【**空白创建**】。

![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/93fd2f54-28ee-45ce-86e7-5726188e9350.png)

Figure 42配置新数据字典演示1

根据项目填入所需数据字典内容，然后进行保存或提交等操作。

![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/8aa73bd5-add5-435e-9025-bc774e38a88f.png)

Figure 43配置新数据字典演示2

## 单位/单位组配置

##### 复制单位/单位组

若已在【**工作台-组件类数据标准-单位组**】中已创建并审批通过所需单位组，可直接复制到CRF库中，不必要重新创建。

在【**项目配置-CRF构建-编辑-单位组**】中点击【**从模板复制**】。

![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/a57eb822-9eaf-4b91-a188-b1b65ad062a6.png)

Figure 44-1复制单位/单位组演示1

左侧展示了所有已审批的单位组。点击左侧的图标，可以展开详细查看每个单位组中的单位。您可以根据项目需求选择所需的单位组或单位，最后点击【**复制**】按钮即可。![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/9aeaff4f-8fae-4508-83dd-dbef1c908116.png)

Figure 44-2复制单位/单位组演示2

## 配置新单位/单位组

在【**项目配置-CRF构建-编辑-单位组**】中点击【**空白创建**】。

![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/8b6ff108-08b7-4f1e-94be-9330396a10f8.png)

Figure 45-1配置新单位组演示1

根据项目填入所需单位组内容，然后进行保存或提交等操作。

![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/20f9da40-d1d3-4647-bb47-261e0c98c6d3.png)

Figure 45-2配置新单位组演示2

## 配置检测项

在【**项目配置-CRF构建-编辑-检测项**】中点击【**新建检测项**】。

![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/118022e9-5d58-478d-9bbb-9804dccf7d04.png)

Figure 46-1 配置新检测项演示1

根据项目填入所需检测项内容，然后进行保存操作。具体的添加步骤如下：

*   **步骤 1：填写检测项基本信息（必填）**
    
    *   检测项 OID：系统唯一标识，用于数据关联，需全局唯一；
        
    *   检测项名称：业务展示名称，供研究者识别，要求规范不重复；
        
*   **步骤 2：配置数据字典（定性检测项必填）**
    
    *   数据字典 OID / 名称：下拉选择业务匹配的字典，名称自动带出；
        
    *   枚举值列表：设置编码值、展示名称、是否需要详细说明及应用状态，序号和更新时间由系统自动生成，支持删除；
        
*   **步骤 3：配置单位组（定量检测项必填）**
    
    *   切换至单位组标签，为定量检测项绑定计量单位，可设置默认单位与生效状态，定性检测无需配置；
        
*   **步骤 4：保存配置**
    
    *   点击创建，校验通过后保存并生效；点击取消，放弃当前配置并关闭弹窗。
        

![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/f50f1600-60f8-4d6a-b642-32419b7c0a68.png)

Figure 46-2 配置新检测项演示2

## 配置实验室

在【**项目配置-其他配置-实验室管理**】中点击【创建实验室】。点击部署按钮可一键部署实验室到相关的环境下。

![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/0a07b1c8-1ac5-4bde-9e63-af7525eda578.png)

Figure 47-1 配置实验室演示

按要求填写 / 选择实验室名称、状态、分层因素（三项必填），按需填写备注；点击「创建」，系统校验通过后保存实验室信息，同步生效至系统；点击「取消」，放弃配置并关闭弹窗。

![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/0a24b54a-9230-45e4-97fa-3640a2ae146e.png)

Figure 47-2 创建实验室演示弹窗

点击实验室名称，进入正常值的添加弹窗，支持正常值的新增、编辑、复制、删除、恢复等全生命周期管理，适配定量 / 定性两类检测项的正常值配置规则。

*   1. 列表展示与检索
    
    *   列表展示检测项 OID、检测项名称、正常值范围（范围类型 / 上限 / 下限）、单位、操作栏全量字段
        
    *   支持按检测项名称模糊搜索，快速定位目标检测项
        
*   2. 核心操作功能
    
    *   复制：一键复制现有检测项的正常值配置，快速生成新条目，提升批量配置效率
        
    *   编辑：进入编辑态，修改检测项的范围类型、上下限、单位等信息，调整已有检测项的正常值范围
        
    *   删除：对已配置检测项执行逻辑删除，支持后续恢复，用于停用不再使用的检测项
        
    *   恢复：恢复已逻辑删除的检测项，使其重新展示在列表中，用于误删或恢复停用检测项的场景
        
    *   保存：保存新增 / 编辑的检测项配置，完成规则校验后入库，用于新增 / 修改检测项后的提交操作
        
*   3. 正常值配置
    
    *   定量检测项：支持配置范围类型（定量）、上限（支持≤、< 等关系符）、下限（支持 =、≥等关系符）、单位（如 g/l、kg）
        
    *   定性检测项：支持配置阴性 / 阳性等定性结果，无需设置数值上下限
        
    *   支持点击「添加正常值范围」新增空白检测项行，完成配置后保存
        

![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/2c964818-0c67-4b74-8238-6f722d26c2e3.png)

Figure 47-3配置正常值范围演示

实验室详情页，弹窗支持展示实验室完整基础信息，包含实验室名称、研究中心、分层因素、最近部署时间、最近推送时间、备注等核心字段。支持查看已配置实验室的全量属性，用于快速核对实验室配置信息。

![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/148a50e9-a9a8-4537-8284-2060a2681d6d.png)

Figure 47-4 实验室详情查看弹窗

正常值范围推送：将实验室最新配置的正常值范围同步至已录入的历史数据，并重新执行相关规则计算，保障历史数据的异常判定与最新标准一致。适用场景：实验室正常值规则更新后，批量修正历史数据的异常标记，确保数据合规性。

![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/4913e6a1-ecb6-4949-9511-93b910e639df.png)

Figure 47-4 实验室详情查看弹窗

异常结果的可视化提示，系统会自动将检测结果与配置的正常值范围做比对，通过视觉强化突出异常。如红色字体、高于正常值范围展示红色向上箭头、低于正常值范围展示绿色向下箭头。

![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/b80978ea-0627-4e82-95ee-33a3486856c6.png)

Figure 47-5 实验室详情查看弹窗

# DBD 构建访视日程

## 访视矩阵

       访视矩阵是一种结构化的日程规划工具，用于系统梳理临床试验过程中所有访视的安排，包括访视的类型、时间窗口、关联的表单、数据收集要求等关键信息。

       您可以在【**项目配置-编辑项目-CRF构建**】进入【**访视-访视矩阵**】。

### 可用表单信息列表

**数据来源**

表单信息来源于系统**「表单」**组件中配置的数据，按表单组件列表内的原始顺序展示。

**筛选功能**

*   支持通过**「表单 OID」**和**「表单名称」**进行搜索筛选。
    
*   筛选后仅显示匹配的表单数据，不影响原始表单列表顺序。![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/1c26570b-5558-48cd-92f2-e77eb491c740.png)
    

Figure 48访视矩阵可用表单列表演示

### 新建访视事件

  点击事件名称右侧的**「...」**图标，弹出操作菜单。选择**【新增事件】**。若添加位置为两类访视的分界线，默认归入左侧访视类型。![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/46a793c5-0598-4332-9825-14fc6d4582d6.png)

Figure 49新建访视事件演示1

         在【新增事件】面板中，输入必填字段并单击【**创建**】。![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/5ab11c51-e6fa-4249-8ecc-1601b6490be5.png)

Figure 50新建访视事件演示2

字段内容输入说明：

*   事件代码：必填，限制仅支持大小写字母、数字，限制50个字符；
    
*   中文显示名称：必填，不限制填写内容格式，限制200个汉字；
    
*   访视填写说明：非必填，不限制填写内容格式；
    
*   导出访视名称：必填，不限制填写内容格式；
    
*   导出访视标签：必填，不限制填写内容格式；
    
*   重复性操作：可勾选**【可重复访视】**并设置重复上限，限制填写正整数。
    

#### 编辑访视事件

 点击事件名称右侧的**「...」**图标，弹出操作菜单。选择【**编辑事件**】，在页面右侧弹出操作可选项，支持编辑事件。在【**编辑事件**】面板中，输入必填字段并单击【保存】。![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/46a793c5-0598-4332-9825-14fc6d4582d6.png)

Figure 51编辑访视事件演示1

![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/0c7cf081-ee4a-4461-8c76-9517e5a8a0c8.png)

Figure 52编辑访视事件演示2

字段内容输入说明：

*   事件代码：必填，限制仅支持大小写字母、数字，限制50个字符；
    
*   中文显示名称：必填，不限制填写内容格式，限制200个汉字；
    
*   访视填写说明：非必填，不限制填写内容格式；
    
*   导出访视名称：必填，不限制填写内容格式；
    
*   导出访视标签：必填，不限制填写内容格式；
    
*   重复性操作：可勾选**【可重复访视】**并设置重复上限，限制填写正整数。
    

#### 删除访视事件

       点击事件名称右侧的**「...」**图标，选择**「删除事件」**。若当事件下已选用了表单，不允许删除。![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/aba3ac3d-7c02-48f0-b35e-06dd48adcbf4.png)

Figure 53编辑访视事件演示3

#### 调整访视表单顺序

点击事件名称右侧的**「...」**图标，弹出操作菜单。选择【**调整表单排序**】。![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/c7cc6e60-0e26-4609-be1a-b28787b2c91c.png)

Figure 54调整访视表单顺序演示1

       长按事件单元格，拖动至目标位置即可调整顺序。支持跨访视类型拖动，拖动后事件自动归属到目标分类下。![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/8a7a0ec7-9be7-4f37-8a93-2bd517eae6be.png)

Figure 55调整访视表单顺序演示2

### 事件选用表单

       在事件列中找到目标表单对应的复选框，勾选即可关联该表单。勾选后，复选框内将按勾选顺序显示排序数字（如 1、2、3...），代表表单在该事件中的采集顺序。

       取消选用，复选框恢复未勾选状态，同事件下其他表单的排序序号自动重新计算并更新。

       注：表单顺序是通过在复选框内回显排序序号进行展示，不会变更左侧表单列表和表单行的顺序。![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/5c1601ab-3de0-4b53-beaf-f7edfaea5b50.png)

Figure 56事件选用表单演示

### 调整访视顺序

首先点击【**项目配置-CRF构建-访视**】中右侧红框中的图标。![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/63bac142-452a-4fc5-8241-8872f9903a8f.png)

Figure 57调整访视顺序演示1

然后，鼠标拖拽左侧图标进行顺序排放。![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/b8fe0b30-ec8e-4f33-ac74-0621f236954a.png)

Figure 58调整访视顺序演示2

## 访视流程

### 创建访视流程

       您可以在【项目配置-编辑项目-CRF构建】进入【访视-WorkFlow】。

#### 普通访视计划

       默认初始状态为普通访视计划，访视顺序按照访视矩阵中设置的访视顺序，不可删除 WorkFlow 中的相关访视。![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/9a5025c0-1ae3-4459-a471-326bb08c2618.png)

Figure 59普通访视计划演示

#### 动态访视计划

        点击A区域的【动态访视计划】，C区域中画布默认为空，可点击B区域访视载入画布区域。![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/b392ef9e-4cff-44d6-b9b7-d25763295da7.png)

Figure 60动态访视计划演示1

       鼠标悬停于C区域的某个访视上，会出现‘＋’‘-’两个符号，点击‘＋’号出现【访视节点】和【条件节点】两个选项。

![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/KM7qeobGQZ0rklpj/img/f5119755-39d5-41ad-a956-f5916504695f.png)

Figure 61动态访视计划演示2

![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/ddb54e78-6865-4161-a0ca-b215497cc234.png)

Figure 62动态访视计划演示3

       点击【访视节点】，可以添加一个访视。![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/ecfe305d-6315-416d-970e-15a52327c890.png)

Figure 63动态访视计划演示4

       点击【条件节点】，可为当前访视连线添加条件设置。![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/ccd7a335-d0e0-4f72-892e-97d7d4b9ef2f.png)

Figure 64动态访视计划演示5

| **注**<br>**意** | *   动态访视流程配置并保存后，系统将在【逻辑规则】列表自动生成相关的逻辑规则。<br>    <br>*   修改动态访视流程后，需单独进行逻辑规则的部署！ |
| --- | --- |

#### 基本设置功能

       “基线访视时间对象” 默认显示为 “空”，点击右侧【选择数据对象】按钮，唤起对象选择器弹窗。对象选择器中仅展示当前项目下 eCRF 相关的**时间或日期类型数据点**（其他类型字段不显示），可通过搜索框输入字段名称或 OID 快速定位。选中目标字段后，点击对象选择器底部【确认】按钮，页面将自动回显所选字段的名称及路径，该字段的实际录入值将作为后续访视窗口计算的基准时间。

![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/fd5a8307-1887-4911-be12-ba99aea1cea1.png)

Figure 65基本设置功能演示

基线访视时间对象限制说明：

*   必须选择时间或日期类型字段，否则对象选择器中不显示该字段。
    
*   该字段的实际录入值（如试验参与者的实际入组日期）将作为所有后续访视窗口计算的基准（例：某访视窗口为 “基线日期 + 14 天 ±3 天”，则根据实际入组日期动态计算）。
    

### 编辑访视节点

       点击访视流程中的单个访视，将展示配置访视的具体内容。![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/d69179aa-0031-43bd-a748-8f84bc67d8a3.png)

Figure 66编辑访视节点演示

#### 访视窗口设置

**访视时间参考对象设置**：在 “基准访视时间对象” 下拉菜单中，可以选择基线访视时间、上一次访视时间、自定义对象（必须选择时间或日期对象的变量）、固定时间。选择后，系统自动将该时间作为计划访视时间的计算起点。

| **基线访视时间** | **上一次访视时间** |
| --- | --- |
| ![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/KM7qeobGQZ0rklpj/img/04cf3393-3619-4cad-bbc8-1bdcc1abf4c1.png) | ![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/KM7qeobGQZ0rklpj/img/5acf9250-5c4b-42ee-84dc-738214b33987.png) |
| **自定义对象** | **固定时间** |
| ![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/KM7qeobGQZ0rklpj/img/890eac31-6d59-4499-acae-35c93ef663a2.png) | ![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/KM7qeobGQZ0rklpj/img/6cb23583-7463-4efe-b0f7-9da8b4f3053d.png) |

Figure 67访视窗口设置演示1

**实际访视时间对象设置：**使用对象选择器选择的一个时间字段作为实际访视发生的发生时间，对象选择器的范围，同「基线访视时间」。用于校验实际时间是否在计划窗口内

**计划访视时间偏移设置：**在 “计划访视时间偏移” 输入框中，填写1-999的整数。用于设置基准时间到计划访视时间的天数偏移（基准时间 + 偏移天数 = 计划访视时间点）。

**访视窗口：**定义访视可接受的时间范围（计划访视时间点 ± 窗口天数）。在 “左窗口” 输入框填写左侧偏移天数（允许为负数，如 “-3” 表示提前 3 天）。在 “右窗口” 输入框填写右侧偏移天数（允许为正数，如 “+5” 表示延后 5 天）。偏移天数要求取值范围（0，±999】，且要求右窗口数值必须大于左窗口。

**超过几日未录入算逾期：**定义访视后多久未录入数据视为 “逾期”，用于系统提醒和状态判断。若项目配置中 “其他设置 - 访视提醒设置 - 逾期未录入相关设置” 已配置，此处默认显示该值，可直接修改。若项目未配置，可直接填写单个访视的逾期天数。填写数值要求1-999的整数。![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/d69179aa-0031-43bd-a748-8f84bc67d8a3.png)

Figure 68访视窗口设置演示2

#### 访视提醒设置

**（一）访视预警提醒**

**选择访视状态：**在 “访视状态为” 选项中，根据需求选择 “应录未开始录入” 或 “应录未完成录入”。

**设置时间条件：**在 “时间条件为” 的输入框中，输入一个整数，表示在访视窗口左边界前多少日开始提醒。例如，输入 “3”，则系统会在访视窗口左边界前 3 天开始提醒相关人员。

**选择提醒方式：**根据实际需求，勾选 “系统标识”“发质疑”“系统消息通知” 中的一种或多种。勾选 “系统标识”，系统会在相应位置进行标识提醒；勾选 “发质疑”，会自动发送质疑信息；勾选 “系统消息通知”，相关人员会收到系统消息提醒。

**（二）访视超窗提醒**

**选择提醒方式：**根据需求勾选 “系统标识”“发质疑”“系统消息通知” 中的一种或多种，设置方式与访视预警提醒的提醒方式设置相同。

**（三）实际访视时间核查快捷设置**

**选择核查规则：**根据需要勾选 “未来日期或时间 (质疑)”“早于当前访视时间 (质疑)”“等于或晚于下一个访视时间 (质疑)” 中的一种或多种。勾选 “未来日期或时间 (质疑)”，如果实际访视时间是未来日期或时间，系统会发出质疑；勾选 “早于当前访视时间 (质疑)”，如果实际访视时间早于当前访视时间，系统会发出质疑；勾选 “等于或晚于下一个访视时间 (质疑)”，如果实际访视时间等于或晚于下一个访视时间，系统会发出质疑。![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/d69179aa-0031-43bd-a748-8f84bc67d8a3.png)

Figure 69访视提醒设置演示

#### 访视别名设置

       动态访视计划的访视节点设置多出一个【访视别名设置】，在单个试验参与者的 eCRF 的详情，相关命中动态访视的试验参与者，在访视菜单将展示访视别名。字符长度要求（0，50】。

![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/d69179aa-0031-43bd-a748-8f84bc67d8a3.png)

Figure 70访视别名设置演示

### 删除访视节点

       鼠标悬停于某个访视上，会出现‘＋’‘-’两个符号，点击‘-’号，确认删除将删除该访视及以下的全部访视内容。![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/e54e51c7-8167-4e04-a6df-15e3cf942644.png)

Figure 71删除访视节点演示1

![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/KM7qeobGQZ0rklpj/img/f43fedbe-ea9c-4e11-a046-234261c66d42.png?x-oss-process=image/crop,x_0,y_59,w_1912,h_895/ignore-error,1)

Figure 72删除访视节点演示2

### 添加条件配置

       将鼠标悬停（hover）在访视之间的连线上，连线旁会显示 “添加条件” 的加号（+）图标。点击加号图标，即可为当前访视连线添加条件设置。单层访视下，支持添加的条件设置个数范围为（1,10】。当已添加条件达到 10 个时，加号图标变为不可点击状态，无法继续添加。

![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/KM7qeobGQZ0rklpj/img/476e8a95-f91b-4d34-955e-75684a727b64.png)

Figure 73添加条件配置演示1

**条件名称设置：**在条件设置的输入框中，输入自定义的条件名称，支持自定义条件名称，长度限制为（0,50】个字符，用于标识条件的用途，便于区分和管理多组条件。

**具体条件设置：**单条条件语句支持选择 eCRF 中已配置的数据对象（如字段、表单中的具体数据项），支持比较运算符（包括等于（=）、不等于（≠）、大于（>）、小于（<）、大于等于（≥）、小于等于（≤））和包含运算符（ “IN”“NOT IN”）在表达式中使用。

**单组多条件（且关系）：**在同一组条件中，可添加多条条件语句，数量限制为（0,99】，单组内的多条件之间默认为 “且”（AND）关系，即所有条件需同时满足，该组条件才生效。

**多组条件（或关系）：**支持添加多组条件，组数限制为（0,99】，多组条件之间默认为 “或”（OR）关系，即任意一组条件满足时，整体条件生效。

![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/KM7qeobGQZ0rklpj/img/0e26595f-9d99-441b-b52b-18822eefc021.png?x-oss-process=image/crop,x_0,y_53,w_1912,h_901/ignore-error,1)

Figure 74添加条件配置演示2

### 删除条件配置

       点击【自定义筛选条件】右侧删除符号后点击【保存】，即删除该条件配置。删除某一条件，则该条件及以下的全部内容级联删除。当同一条件分支只有两条时，删除其中一个条件，则另一条件的配置值也将被删除。未被删除的条件下的分支将变为主干分支。

![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/KM7qeobGQZ0rklpj/img/28405a5f-3e94-4bde-ac32-78e7b2df44ea.png?x-oss-process=image/crop,x_0,y_53,w_1912,h_901/ignore-error,1)

Figure 75删除条件配置演示1

### 访视窗口的计算

*   确定基准访视时间：选择【基准访视时间对象】 作为计算起点；
    
*   计算计划访视时间点：填写【计划访视时间偏移】，计划访视时间点=基准访视时间+偏移天数；
    
*   设置访视窗口范围：访视窗口=\[计划访视时间点+左窗口  ，计划访视时间点+右窗口\]；
    
*   校验实际访视时间：通过 【实际访视时间对象】 选择记录实际访视时间的字段，系统自动校验该时间是否在访视窗口内；
    
*   设置逾期规则：在 【超过几日未录入算逾期】 中填写1-999 的整数，系统根据实际录入时间判断是否逾期：逾期判断=实际录入时间>计划访视时间点+右窗口+逾期天数；
    

**总结公式**：

**访视窗口=\[基准时间+偏移天数+左窗口,基准时间+偏移天数+右窗口\]**

**逾期时间=基准时间+偏移天数+右窗口+逾期天数**

![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/KM7qeobGQZ0rklpj/img/554ab08a-350c-41b5-9652-4799db42cb67.png)

Figure 76访视窗口计算演示

## 访视列表

       您可以在【项目配置-编辑项目-CRF构建】进入【访视-访视列表】。访视列表会从左至右展示 WorkFlow 的分支，包括事件 OID、事件名称、访视窗口（基线访视时间对象、实际访视时间对象、计划访视时间偏移、访视窗口、超过几日未录入算逾期）、按计划重复访视（重复次数、计划访视日期、访视窗口）、访视提醒（访视状态、时间条件）。![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/4675d6e3-c409-4796-9b26-37f0614b31bb.png)

Figure 77访视列表演示

## 访视矩阵、访视流程的部署

访视矩阵、访视流程随 eCRF 一起部署并生效

       您可以在【项目配置-编辑项目-CRF构建】进入【摘要】。点击【部署UAT】即跳转至部署界面。![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/954e73d0-30db-4f39-ac04-fd726630446f.png)

Figure 78访视矩阵、访视流程的部署演示1

       在部署界面左侧，选择环境；界面右侧，选择研究中心是否更新。![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/f6d5d3c4-2cc4-4713-8c5e-df41f27779db.png)

Figure 79访视矩阵、访视流程的部署演示2

       点击【确认】后，弹窗显示UAT部署执行结果。![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/KM7qeobGQZ0rklpj/img/9f20a82a-8c7c-4697-bc76-cc4e99bf1372.png?x-oss-process=image/crop,x_0,y_61,w_1912,h_893/ignore-error,1)

Figure 80访视矩阵、访视流程的部署演示3

        页面下方【部署信息-UAT部署记录】内可查看部署明细信息。![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/f353df4a-8c90-4c84-97a9-e40481cf7d22.png)

Figure 81访视矩阵、访视流程的部署演示4

# DBD 构建逻辑规则

## 规则语法

### 语法格式约定

| **规则分类** | **语法拆解** |  |  | **基本语法** |
| --- | --- | --- | --- | --- |
| 衍生计算 | 定义<目标对象> | 为 <表达式> |  | 定义<目标对象>为<运算表达式> |
| 动态激活 | 激活 <目标对象> | 当且仅当 <条件表达式> |  | 激活<目标对象>，当且仅当<表达式> |
|  | 激活<目标对象1> <目标对象2> ... <目标对象n> | 当且仅当 <条件表达式> |  |
| 逻辑核查 | 对于<目标对象> | 符合<结果表达式> | 则<触发质疑> | 对于<目标对象>，期望<结果表达式> ，则<触发质疑> |
|  | 对于<目标对象> | 符合<结果表达式> 当<条件表达式> | 则<触发质疑> | 对于<目标对象>，期望<结果表达式>当<条件表达式> ，则<触发质疑> |
|  | 对于<目标对象> | 符合<结果表达式> | 否则<触发质疑> | 对于<目标对象>，期望<结果表达式>当<条件表达式> ，否则<触发质疑> |
|  | 对于<目标对象> | 符合<结果表达式> 当<条件表达式> | 否则<触发质疑> | 对于<目标对象>，期望<结果表达式>当<条件表达式> ，否则<触发质疑> |

### 数据类型

| 数据控件 | 数据类型 | 数据格式 |
| --- | --- | --- |
| 文本控件（单/多行文本） | 字符串（String） | $m |
| 数字控件 | 整数（Integer） | m |
|  | 整数（Integer） | m+ |
|  | 双精度浮点（Double） | m.n |
|  | 双精度浮点（Double） | m.n+ |
|  | 双精度浮点（Double） | m+.n |
|  | 双精度浮点（Double） | m+.n+ |
| 选择器控件 | 数据词典（Codelist） | （单选） |
|  | 数据词典（Codelist） | （多选） |
| 日期控件 | Date | yyyy-MM-dd |
|  | Date | yyyy/MM/dd |
|  | Partial\_Date | yyyy-MM-dd(U) |
|  | Partial\_Date | yyyy/MM/dd(U) |
| 时间控件 | Time | HH:mm:ss |
|  | Partial\_Time | HH:mm:ss(U) |
| 日期时间控件 | DateTime | yyyy-MM-dd HH:mm:ss |
|  | DateTime | yyyy/MM/dd HH:mm:ss |
|  | Partial\_DateTime | yyyy-MM-dd HH:mm:ss(U) |
|  | Partial\_DateTime | yyyy/MM/dd HH:mm:ss(U) |

### 运算符

| 序号 | 运算符类型 | 运算符 | 计算原则及输出 |
| --- | --- | --- | --- |
| 1 | 算术运算符 | +(加) | 算术运算符的结果通常是一个数值；  <br>运算符的一边或两边为 Null，则结果为 Null  <br>数字支持的运算：<br>• 数字 + 数字 = 数字  <br>• 数字 + 字符串（为数字的字符串） = 数字 |
|  |  | \-（减） |
|  |  | \*（乘） |
|  |  | /（除） |
|  |  | ^（幂 ） |
|  |  | %（取模） |
| 2 | 比较运算符 | \=（等于） | 比较运算符的结果为逻辑值，True 或 False |
|  |  | !=（不等于） |
|  |  | <（小于或早于） |
|  |  | \>（大于或晚于） |
|  |  | <=（小于等于或早于等于） |
|  |  | \>=（大于等于或晚于等于） |
| 3 | 逻辑运算符 | And（且） | \- |
|  |  | Or（或） | \- |
|  |  | Not（不） | \- |

## 对象及路径

什么是目标对象 ？逻辑规则实际作用在目标对象上，可以通过路径来标识的 eCRF 数据点；

什么是参与对象 ？逻辑规则实际参与运算数据点，是函数或者表达式的入参条件；

### 场景实例

EDC 场景下的对象路径：项目-版本-事件组-事件**\[记录\]**\-表单**\[记录\]**\-字段组**\[记录\]**\-字段

![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/beea8901-cca3-43ce-a812-b4a67bbe2c13.png?x-oss-process=image/crop,x_0,y_0,w_1452,h_722/ignore-error,1)

Figure 82示意图：对象选择器选择路径

| 定义「采样日期年龄」为Age(「采样日期」,「出生日期」） |  |
| --- | --- |
| 表达式示例 | 路径示例 |
| 使用辅助符号示例<br>\[下标：\*s \]LBAGE = Age （LBDAT, BIRTHDAY） | 目标对象 LBAGE 的取值路径：\* EG/ \* E /Ibbr/ Ibhq / LBAGE<br>参与对象 LBDAT 的取值路径：$EG / $E/ Ibbr / Ibhq / LBDAT<br>参与对象 LBDAT 的取值路径：$EG / $E/ Ibbr / Ibhq / BIRTHDAY |
| 未使用辅助符号示例<br>LBAGE = Age （LBDAT, BIRTHDAY） | 目标对象 LBAGE 的取值路径：EG\_MAIN/ EVENT\_SCREEN\[1\] / Ibbr\[2\] / Ibhq\[9/LBAGE<br>参与对象 LBDAT 的取值路径：EG\_MAIN/ EVENT\_SCREEN\[1\] / Ibbr\[2\] / Ibhq\[9\] / LBDAT<br>参与对象 LBDAT 的取值路径：EG\_MAIN/ EVENT\_SCREEN\[1\] / Ibbr\[2\] / Ibhq\[9\] / BIRTHDAY |

### 对象属性

选择完【对象路径】将对【对象属性】进行选择，以确认规则表达式最终传入的参数具体是什么。

| 属性名称 | 属性含义 |
| --- | --- |
| value | 当前对象的值 |
| OID | 当前对象的OID |
| LiteralValue | 当前对象的数据字典的解码值 |
| unit | 当前对象的单位 |
| IGOID | 当前对象所对应的字段组的 OID |
| name | 当前对象的中文显示名称 |

![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/jP2lRYj7KQJomO8g/img/4f1950bd-9e7f-416d-beba-491561388631.png)

Figure 83示意图：规则编辑的相关属性

## 函数

| 函数类型 | 函数名称 | 表达式 | 描述 |
| --- | --- | --- | --- |
| 日期函数 | dateApart | dateApart(x, y) | *   计算两个日期之间的差值（x-y），输入参数x和y分别代表两个日期，结果可以为负数；<br>    <br>*   x,y 不是完整日期，无法实际计算出差值时，则返回 null ，不再执行计算； |
|  | timeDiff | timeDiff(u,x,y) | *   timeDiff 时间间隔获取<br>    <br>*   u：时间间隔单位（年yy，月MM，周ww，日dd，时hh，分mm，秒ss）<br>    <br>*   x：字段代码，被减数日期时间，必须为完整型日期时间<br>    <br>*   y：字段代码，减数日期时间，必须为完整型日期时间 |
|  | edate | edate(x,y) | *   时间日期组合<br>    <br>*   x（必选）：起始日期，可以是直接输入的日期字符串（如"2024/1/1"）、单元格引用（如A2）或返回日期的其他函数（如TODAY()）。输入时需用双引号包裹日期字符串。<br>    <br>*   y（必选）：± 整数，需要向前或向后调整的月数。正数为未来日期，负数为过去日期。 |
|  | timeserial | timeserial(x1,x2,dd,v1,v2) | *   时间范围内判断<br>    <br>*   格式：timeserial(x1,x2,dd,v1,v2)<br>    <br>*   x1:字段代码,下限<br>    <br>*   x2:字段代码，上限<br>    <br>*   x1-x2（晚于）的天数在【v1，v2】区间内，返回T，注意：区间包含端点值<br>    <br>*   dd:dd/hh/mm/ss:dd(天)/hh(小时)/mm(分钟)/ss(秒)<br>    <br>*   v1:数值/∞,下限<br>    <br>*   v2:数值/∞,上限 |
|  | nottimeserial | nottimeserial(x1,x2,dd,v1,v2) | *   时间范围外判断<br>    <br>*   格式：nottimeserial(x1,x2,dd,v1,v2)<br>    <br>*   x1:字段代码,下限<br>    <br>*   x2:字段代码，上限<br>    <br>*   x1-x2（晚于）的天数不在【v1，v2】区间内，返回T，注意：区间包含端点值<br>    <br>*   dd:dd/hh/mm/ss:dd(天)/hh(小时)/mm(分钟)/ss(秒)<br>    <br>*   v1:数值/∞,下限<br>    <br>*   v2:数值/∞,上限 |
| 数值函数 | floor | floor(x) | *   对数值进行向下取整 |
|  | round | round(x) | *   对数值进行四舍五入 |
|  | inrange | inrange(value, min, max) | *   区间内判断<br>    <br>*   格式：inrange(x,lb,ub,1)<br>    <br>*   x:字段代码<br>    <br>*   lb:下限<br>    <br>*   ub:上限<br>    <br>*   第4个参数表示是否包含边界，1,包含;0,不包含 |
|  | notinrange | notinrange(x,lb,ub,1) | *   区间外判断<br>    <br>*   格式：notinrange(x,lb,ub,1)<br>    <br>*   x:字段代码<br>    <br>*   lb:下限<br>    <br>*   ub:上限<br>    <br>*   第4个参数表示是否包含边界，1,不包含;0,包含 |
|  | toNumber | toNumber(x) | *   将 x 转化为数值<br>    <br>*   eg：“3.14”->3.14,"1 分"-> 0 |
| 自定义函数 | toTimestamp | toTimestamp（x,y） | *   toTimestamp 计算日期时间的时间戳<br>    <br>*   x ：完整日期类型<br>    <br>*   y ：完成时间类型<br>    <br>*   x,y加和后组成完整的时间日期类型，返回时间戳；<br>    <br>*   如果x,y 中存在部分日期和部分时间，无法转化为具体的日期时间，则函数抛出异常，不执行计算 |
| 自定义函数 | timeDiffWithinAday | timeDiffWithinAday(u,x,y) | *   timeDiffWithinAday 一天内的时间间隔获取<br>    <br>*   u：时间间隔单位（时hh，分mm，秒ss）<br>    <br>*   x：被减数时间，支持 HH:mm:ss 及 HH:mm 两种时间格式<br>    <br>*   y：减数时间，支持 HH:mm:ss 及 HH:mm 两种时间格式<br>    <br>*   如果x,y 的格式不一致或为空时，则函数抛出异常，不执行计算 |
| 自定义函数 | lbIsNormal | lbIsNormal(x,y) | *   判断检查结果 x 是否在实验室正常值范围y内，返回布尔值，实验室相关逻辑规则函数支持 |
|  | getSite | getSite | *   根据中心选取规则范围<br>    <br>*   x是固定常量字符串值: #var\_code ,禁止输入其他字符，以及嵌套单双引号，例如：getSiteCode(#var\_code )，函数会返回提交的试验参与者所在中心的编码。例如：getSiteCode(#var\_code ) = '99' And \[其他配置\] |
| 聚合函数 | isna | isna(x) | *   判断x是否为缺失值（NA），返回布尔值 |
|  | notna | notna(x) | *   判断x是否不为缺失值（NA），返回布尔值 |
|  | include | include(x, set) | *   包含<br>    <br>*   格式： include(x1,\[‘v1’,‘v2’,‘v3’\])<br>    <br>*   x1：字段代码<br>    <br>*   v1、v2、v3:可选值 |
|  | notinclude | notinclude(x, set) | *   不包含<br>    <br>*   格式：notinclude(x1,\[‘v1’,‘v2’,‘v3’\])<br>    <br>*   x1：字段代码<br>    <br>*   v1、v2、v3:可选值 |

## 语法错误说明

1.  单数据点单规则：
    
    1.  **基本符号校验：**
        
        1.  **1、括号匹配：**表达式中的圆括号 ()、方括号 \[\] 和花括号 {} 必须正确配对。例如，(a + b) \* c 是有效的，而 (a + b \* c 是无效的。
            
        2.  **2、运算符前后必须有操作对象：**确保所有的运算符两侧都有合法的操作数。例如，a + b 是有效的，而 + b 或 a + 是无效的。
            
        3.  **3、运算符不可连接：**比如：a ++ 在表达式中是无效的，要做错误提醒
            
    2.  **数据类型一致性：**
        
        1.  **1、运算符与数据类型的一致性匹配：**需要确保表达式中的操作数类型与运算符的要求一致。例如，3 + "apple" 在某些语言中会导致类型错误。整数与字符串不能直接相加
            
        2.  2、**隐式类型转换：**如果支持隐式类型转换，则需要校验转换的合理性。例如，在 var result = "3" + 4; 中，如果 result 被期望为数值类型，需要对字符串 “3” 进行整数的转换
            
    3.  **函数结构或变量缺失：**校验函数调用的参数数量和类型是否正确。例如，round(a) 需要一个参数，而 round() 则是无效的。
        
    4.  **条件值的声明和定义：**确认变量在使用前已经被声明并且具有有效的值。例如，某函数(x) 在未声明 x 之前是无效的，要做出相关的提醒
        
2.  单数据点多规则：
    
    1.  **重复检查**：规则是否重复进行校验
        
    2.  **输出冲突检测**：规则输出冲突校验，配置条件一致，输出结果不一致，提交规则时进行校验
        
    3.  **嵌套错误检查**：规则嵌套值错误校验
        

## 逻辑管理列表

进入规则管理列表的功能入口：

1.  【项目配置】-【CRF 构建】-【逻辑规则】Tab 中进行规则管理；
    
2.  【项目配置】-【CRF 构建】-【摘要】-【逻辑规则快捷面板】，快捷面板展示：规则总条数以及最近一条规则的更新时间；
    

管理规则的范围：

| 序号 | 规则的管理范围 |
| --- | --- |
| 1 | 在【规则管理列表】中创建的相关逻辑规则 |
| 2 | 通过系统逻辑自动生成的相关逻辑规则 |

在【逻辑规则】模块中，【规则管理列表】的 Tab 分为：规则列表、UAT 或 PROD相关 Tab（根据【项目配置】-【CRF 构建】-【环境】中的配置环境名称而定）；

1.  【规则列表 】、【UAT 或 PROD列表】的筛选条件：
    
    1.  规则类型：衍生计算、表内激活、动态激活、逻辑核查
        
    2.  规则状态：开启、关闭
        
    3.  ${目标对象/参与对象}的 OID 和中文名称的模糊搜索
        
        1.  目标对象范围：当前 eCRF 版本下作为目标对象参与规则计算的非停用的数据点
            
        2.  参与对象范围：当前 eCRF 版本下作为参与对象参与规则计算的非停用的数据点
            
2.  规则列表 Tab的规则列表字段说明
    
    1.  规则 OID，注意系统自动生成的规则OID 前缀为 SYSR\_${规则类型缩写}\_${六位时间戳}
        
    2.  规则名称，可点击打开规则配置相关的详情页面
        
    3.  规则类型，展示相关的规则类型的分类
        
    4.  逻辑规则，展示规则的中文可读的语义
        
    5.  规则状态，有效或者无效，可开启/关闭，开启为蓝色，关闭为灰色
        
    6.  规则更新时间：yyyy-MM-dd HH:mm:ss
        
    7.  在UAT 各个环境及PROD环境的的部署状态，最新部署，变更待部署（规则列表更新规则，但未经部署则展示为「变更待部署」）
        
    
    ![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/01c1bbf5-0777-442a-9fa7-ad39c039d52e.png)
    
    Figure 84示意图：逻辑规则列表
    
3.  {UAT/PROD}  Tab的规则列表字段说明：
    
    1.  规则 OID，注意系统自动生成的规则OID 前缀为 SYSR\_${规则类型缩写}\_${六位时间戳}
        
    2.  规则名称，可点击打开规则配置相关的详情页面，只读状态
        
    3.  规则类型，展示相关的规则类型的分类
        
    4.  逻辑规则，展示规则的中文可读的语义
        
    5.  规则状态，只读状态，开启为蓝色，关闭为灰色
        
    6.  {UAT/PROD} 部署时间，yyyy-MM-dd HH:mm:ss
        

![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/765d3aa2-db8d-4448-8e52-714c803c436a.png)

Figure 85示意图：{UAT/PROD}  列表

不同 Tab 列表的规则操作的差异对比：

| 操作项 | 规则列表 Tab | {UAT/PROD}  Tab |
| --- | --- | --- |
| 复制 | 有<br>*   规则列表生成规则：可复制<br>    <br>*   系统自动生成规则：不可复制 | 无 |
| 编辑 | 有<br>*   规则列表生成规则：可编辑<br>    <br>*   系统自动生成规则：不可编辑 | 无 |
| 删除 | 有<br>*    规则列表生成规则：<br>    <br>    *   未部署前：可删除<br>        <br>    *   一经部署后：不可删除<br>        <br>*   系统自动生成规则：不可删除 | 无 |
| 部署 | 有 | 无 |
| 手动运行 | 无 | 有 |

## 创建逻辑规则

### 创建逻辑规则

在【逻辑引擎】菜单下创建逻辑规则：

1.  单击【创建】并选择逻辑规则类型，规则类型有：逻辑核查、衍生计算、动态激活和表内激活；
    
2.  在【逻辑规则基础属性】面板中配置规则的各个属性；
    
    1.  规则 OID：逻辑规则的唯一标识符，项目所有逻辑核查的OID不能重复，OID保存后无法修改；
        
    2.  规则名称：逻辑规则名称，必填，长度（0,1000】；
        
    3.  规则描述，逻辑规则描述，必填，长度（0,1000】；
        
3.  在规则编写器中编写规则，按照规则语法选择相关的目标对象、适合的函数或书写基础的算数运算或逻辑运算表达式，构建规则语句和相关的规则输出（比如：质疑语句的配置、激活状态和非激活状态的配置等）；
    
4.  单击【确定】创建后的规则将存入【规则列表】中；
    

![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/jP2lRYj7KQJomO8g/img/0342c321-5a70-4fe5-94e8-d0709528b915.png)

Figure 86示意图：创建规则

### 使用对象选择器

在选择对象的功能出口上，【点击数据对象输入框】获取焦点，唤起对象选择器：

1.  初始状态
    
    *   A区域：字段路径，默认为空，属性值，默认为空
        
    *   B区域：快捷筛选面板展示快捷筛选，支持【点击】单个层级可定位当前层级的相关内容
        
    *   C区域：展示eCRF 下所有的数据点
        
2.  在【数据对象输入框】中输入相关的关键词，进行模糊搜索
    
    *   B区域：对象选择器可选择的数据层级有：EG、E、F、IG、I 几个数据层级
        
    *   C区域：展示当前数据数据层级关联项：N 项；不同数据层级之间，按照由范围大到小的顺序进行展示
        
        3. 在筛选区域选择相关的数据点路径，并对字段路径的数据值进行选择
        
    *   选择数据路径后，A区域：字段路径，默认回填，属性值，默认为 value
        
    *   可直接选择到数据点展示数据路径，亦可逐级进行检索选择，一直选到数据点
        

4.  点击【清空】按钮可以清空对象的路径进行重新选择
    
    ![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/jP2lRYj7KQJomO8g/img/01e5122a-e603-4bc8-8cc9-39326163b1e8.png)
    
    Figure 87示意图：对象选择器
    
    | **注**<br>**意** | 1.  \[\*s\]：代表对象路径指向多个不同路径的对象；在规则进行计算和执行时，将针对同访视及表单下的规则进行向量式的计算，实例化为多条具体的逻辑规则；<br>    <br>2.  \[\*\]：是指同层级的全部记录，定位同一组件层级的所有对象；<br>    <br>3.  \[$\]：与表达式中第一个对象指向的同一路径，其他对象可使用相对于目标对象的路径进行定位。 比如，$IG 表示与目标对象相同的字段组路径； $EG 表示与对象相同的事件组路径 |
    | --- | --- |
    
    ## 复制逻辑规则
    
    在【规则列表】支持规则复制：
    
    1.点击【复制】按钮，将生成一条新的逻辑规则
    
    *   规则 OID 自动增加后缀 \_{1/2/3...} 数字，首次编辑时，这条规则的 OID 可修改
        
    *   规则描述，内容同原有规则，可进行编辑
        
    *   规则逻辑，内容同原有规则，可进行编辑
        

![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/beb405cb-fa5a-44f3-b8a2-aead1dde0fd4.png)

Figure 88示意图：规则列表

## 编辑逻辑规则

在【规则列表】支持规则编辑，规则编辑的相关约束：

1.  规则**未经部署**到正式环境，可以进行随意编辑，没有约束；
    
2.  规则**一经部署**到正式环境，编辑约束如下：
    

| 场景分类 | 规则类型 | 修改项 | 相关项目 |
| --- | --- | --- | --- |
| 规则编辑 | 逻辑核查 | 目标对象 | 目标对象不可修改 |
|  |  | 参与对象 | 可修改 |
|  |  | 表达式 | 可修改 |
|  | 动态激活/表内激活 | 目标对象 | 可新增或删除 |
|  |  | 参与对象 | 可修改 |
|  |  | 表达式 | 可修改 |
|  | 衍生计算 | 目标对象 | 不可修改 |
|  |  | 参与对象 | 可修改 |
|  |  | 表达式 | 可修改 |

## 删除逻辑规则

在【规则列表】支持规则删除，规则删除的相关约束：

1.  未经部署过的规则，支持删除
    
2.  已经部署过的规则，不支持删除
    

## 部署逻辑规则

在【规则列表】【本地列表】支持对规则向 UAT 或 PROD 环境部署：

1.  点击【部署至 UAT】，弹出部署到 UAT 弹窗，支持部署环境的选择，中心跟随已部署的环境自动更新
    
2.  点击【部署】按钮，进行部署确认
    
    *   弹出消息提醒：后台部署中，运行状态请查看【Task 管理中心】中「规则部署」相关内容
        
    *   部署任务将进入【Task 管理中心】；
        
3.  部署完成后，toast 提醒给创建人，已部署成功! 
    

![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/4b1114e9-d53d-4096-850e-8f1844d8020c.png)

Figure 89示意图：规则列表

![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/2ec75d5d-102b-4163-b138-976045184b53.png)

Figure 90示意图：部署规则弹窗

规则部署的约束：

1.  在【逻辑规则列表】上 eCRF 部署前，【部署至 UAT】按钮不可点击；
    
2.  在【逻辑规则列表】上【部署至 UAT】未经首次部署时，【部署至 PROD】按钮不可点击；
    

| **注**<br>**意** | 1.  eCRF 部署后，逻辑规则才可以进行部署<br>    <br>2.  eCRF 发布后，逻辑规则仍然可以单独进行部署 |
| --- | --- |

## 手动运行规则

### 规则运行的定义

规则运行分为：自动运行、手动运行；

1.  自动运行：规则部署或发布后，根据数据的变化情况或业务前台的其他主动性的业务操作（比如：新录入数据、修改数据或点击保存按钮等），规则按照系统默认逻辑或预定条件配置进行自动运行和触发；
    
2.  手动运行：规则的手动运行通常指的是在某些情况下，由用户或管理员手动触发规则的执行，而不是通过自动化流程或预定调度来执行规则。手动运行规则可以在多种场景下非常有用的，比如在开发和测试阶段验证规则逻辑、特殊情况下手动干预业务流程或者在特定条件下需要立即执行某些或某条规则等。
    

### 手动运行功能说明

在【项目配置】-【CRF构建】-【eCRF 版本】-【逻辑规则】-【{UAT 环境名称 / PROD 环境名称} 】Tab 下支持对规则进行手动运行：

1.  点击【手动运行】按钮，弹出手动运行规则弹窗；
    
2.  在【弹窗】中对规则运行范围的选择：
    
    1.  批量选择全部规则或者模糊搜索规则的OID 或规则名称；
        
    2.  选择中心，中心下拉与试验参与者的下拉级联，先选择中心，再选择试验参与者；
        
    3.  取消中心选择时，相关中心下的试验参与者将从试验参与者筛选列表中剔除，toast 提醒：取消勾选相关中心，该中心下的试验参与者已从试验参与者列表中剔除；
        
3.  点击【确认运行】按钮， toast 提醒：后台计算中，运行状态请查看「Task 管理中心」中「规则运行」相关内容；
    

![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/0987814a-ac44-4008-8170-0a4a5f38fce7.png)

Figure 91手动运行功能说明示意

## 逻辑规则部署记录

在【项目配置】-【CRF构建】-【eCRF 版本】-【摘要】-【部署信息】-【逻辑规则部署记录】查看规则的部署记录；

![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/c7b17b6c-64e2-4a49-a69b-7759031bbfab.png)

Figure 92示意图：规则部署记录

点击【逻辑规则部署记录】中的【查看】按钮，可查看部署规则快照情况：

![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/1X3lE5jrboWQ4lJb/img/14584f39-f0d4-45ea-abdf-84b116d08c43.png)

Figure 93示意图：规则部署快照

## 逻辑核查规则示例

### 逻辑核查规则语法

对于<目标对象> 期望 <表达式>（可选）当/当且仅当<表达式> 则/否则<触发质疑>

该规则意在表达满足一个表达式，触发或不触发质疑；

### 逻辑核查规则示例

检查年龄范围 算术操作符（例如：>、<、=）可用于构建逻辑核查。

以下规则检查对象的年龄是否在规定的范围内；如果不是，则对年龄字段发质疑。![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/jP2lRYj7KQJomO8g/img/33f7dd3c-b534-42ac-96d9-752982fc9cbb.png?x-oss-process=image/crop,x_145,y_61,w_2589,h_1323/ignore-error,1)

Figure 94示意图：逻辑核查实例

## 衍生值规则示例

### 衍生值规则语法

定义<对象> 为 <表达式> 

该规则根据表达式进行计算并将结果赋值给指定的数据对象。

### 衍生值规则示例

**示例 1：**

BMI 计算 例如，在录入了身高和体重，则可以运行衍生值规则根据以下公式计算试验参与者的体重

指数 (BMI)：BMI = weight\_in\_kg ÷ (height\_in\_m ^ 2)

![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/jP2lRYj7KQJomO8g/img/08ffda87-6bd3-4758-9f9c-b81327d8215c.png?x-oss-process=image/crop,x_146,y_62,w_2584,h_1314/ignore-error,1)

Figure 95示意图：BMI 计算实例

**示例 2：**

使用日期函数计算采样日期年龄 ，以下规则使用试验参与者的入组日期和出生日期计算试验参与者当时的年龄。它根据”人口学资料“表单上的”生日“字段 (BIRTHDAY） 和”入组号信息“表单上的”签署日期“字段的值计算出”年龄“字段的值；

实现：

![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/jP2lRYj7KQJomO8g/img/df5e034c-fcb7-4c81-a7fe-9aa0066bd05b.png?x-oss-process=image/crop,x_146,y_62,w_2580,h_1322/ignore-error,1)

Figure 96示意图：采样日期年龄实例

## 动态激活规则示例

### 动态激活语法

激活<对象1> <对象2> ... <对象n> 当且仅当 <条件> 

### 动态激活示例

激活“妊娠检查”表单 为 25 岁以上的女性试验参与者启用”妊娠检查“表单

![image.png](https://alidocs.oss-cn-zhangjiakou.aliyuncs.com/res/jP2lRYj7KQJomO8g/img/a30b83db-bda5-46e1-b7db-d2ecc65dba30.png?x-oss-process=image/crop,x_146,y_57,w_2588,h_1327/ignore-error,1)

Figure 97动态激活示例

# 相关名词解释

| **名词** | **中文解释** |
| --- | --- |
| CRF（Case Report Form） | 病例报告表，是临床试验中用于收集试验参与者相关数据的表格，涵盖了试验参与者的基本信息、试验过程中的观察指标、检查结果等内容。 |
| eCRF（Electronic Case Report Form） | 电子病例报告表。它借助计算机技术和网络平台来进行临床试验数据的收集、记录、传输和管理，相较于传统纸质 CRF，具有数据录入便捷、实时性强、便于数据核查和统计分析等优点。 |
| UAT（User Acceptance Testing） | 用户验收测试，是软件开发或系统实施过程中的一个重要环节。在临床试验相关系统中，UAT 是由最终用户（如临床试验研究人员、数据管理员等）对系统进行全面测试，以验证系统是否符合用户需求和业务流程，确保系统在实际使用环境中能够正常、稳定地运行。 |
| PROD（Production） | 真实环境，指系统正式投入实际临床试验工作的运行环境。与测试环境等不同，PROD 环境中处理的是真实的临床试验数据，用于支持临床试验的日常业务操作，如数据录入、访视管理等。 |
| OID（Object Identifier） | 对象标识符，是用于唯一标识系统中各种对象（如表单、字段、访视事件等）的编码。 |
| SOP（Standard Operating Procedure） | 标准操作程序，是临床试验过程中针对各项操作制定的详细、规范的操作指南。 |
| 访视矩阵 | 一种结构化的日程规划工具，用于系统梳理临床试验过程中所有访视的安排。 |
| 访视流程 | 对临床试验中所有访视环节进行系统性规划和管理的流程体系。它涵盖了访视的创建、设置、执行顺序等内容，可通过专门的操作界面（【项目配置 - 编辑项目 - CRF 构建】下的【访视 - WorkFlow】）进行配置，用于规范和指导临床试验访视工作的开展。 |
| 普通访视计划 | 访视计划的一种默认初始形式，其访视顺序按照访视矩阵中预先设置的访视顺序执行。 |
| 动态访视计划 | 相较于普通访视计划更为灵活的一种访视规划方式，支持在访视之间添加访视节点和条件节点，以实现根据特定条件动态调整访视流程的目的，能更好地适应临床试验中复杂多变的情况。 |
| 访视窗口 | 定义访视可接受的时间范围（计划访视时间点 ± 窗口天数）。 |