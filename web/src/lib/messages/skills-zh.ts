/** Chinese titles and descriptions for all 116 built-in biomedical & research skills. */
import type { Lang } from "@/lib/i18n";

export type SkillCopy = { title: string; description: string };

export const SKILLS_ZH: Record<string, SkillCopy> = {
  "adme-ml-modeling": {
    title: "ADME 单终点机器学习建模（训练与评估）",
    description: "基于带标签实验数据训练、严谨评估并应用 ADME 预测模型（溶解度、渗透性、清除率、蛋白结合、CYP、hERG、血脑屏障等）。",
  },
  "alzheimers-data-sourcing": {
    title: "阿尔茨海默病与痴呆症补充数据检索（BiomniAD）",
    description: "针对阿尔茨海默病或痴呆相关问题，先检索本地 BiomniAD 数据集目录，仅挑选会改变结论的关键数据集并按需下载子集。",
  },
  "antibody-developability-humanization": {
    title: "抗体成药性评估与人源化（序列核查）",
    description: "评估已有抗体序列的成药性风险（聚集、氧化、脱酰胺位点、免疫原性），并通过 CDR 移植完成人源化设计。",
  },
  "api-protein-trials-targets": {
    title: "蛋白、临床试验与靶点 API 调用规范（UniProt / ClinicalTrials / Open Targets）",
    description: "使用 curl 规范调用 UniProt REST、ClinicalTrials.gov v2 与 Open Targets GraphQL 接口的标准写法及常见错误规避。",
  },
  "api-variant-databases": {
    title: "变异数据库调用规范（ClinVar / gnomAD / VEP / dbSNP）",
    description: "通过 NCBI E-utilities、gnomAD GraphQL、Ensembl VEP 与 dbSNP 规范查询遗传变异，包含 gnomAD 变异 ID 匹配技巧。",
  },
  "author-papers-identity": {
    title: "作者论文检索与同名消歧（ORCID 核验）",
    description: "检索学者论文记录，结合 ORCID、合著者与单位区分同名作者，并补充查找 PubMed 未收录的预印本。",
  },
  "binder-antibody-design": {
    title: "结合蛋白与抗体从头设计（从结构到序列）",
    description: "基于靶点三维结构设计新型结合蛋白（微蛋白、纳米抗体、scFv）：骨架生成、序列设计、结构预测与打分筛选。",
  },
  "binding-affinity-ml-model": {
    title: "小分子结合亲和力预测模型（骨架划分基准）",
    description: "利用 ChEMBL 的 IC50/Ki/Kd 数据训练靶点特异性亲和力模型，在分子骨架划分基准上严谨评估后再用于化合物筛选。",
  },
  "bulk-omics-clustering": {
    title: "批量组学样本与特征聚类分析",
    description: "对转录组、蛋白组或代谢组矩阵执行数据驱动的样本/特征聚类，并检验聚类分群的稳定性。",
  },
  "bulk-rnaseq-counts-to-de-deseq2": {
    title: "Bulk RNA-seq 差异表达分析（DESeq2）",
    description: "基于原始计数矩阵执行两组差异表达分析，输出差异基因表、火山图及上/下调基因统计数量。",
  },
  "cancer-cohort-genomics": {
    title: "肿瘤队列体细胞变异频率分析（cBioPortal / TCGA）",
    description: "统计目标基因在各癌种或队列中的突变、扩增与缺失频率，并比较跨癌种/队列的共变异模式。",
  },
  "cell-cell-communication": {
    title: "细胞间通讯分析（单细胞配体-受体互作）",
    description: "从 scRNA-seq 数据推断细胞类型间的配体-受体通讯，构建互作网络可视化并检验组间差异。",
  },
  "cell-surface-antigen-discovery": {
    title: "肿瘤特异性细胞表面抗原发现（CAR-T / ADC / 双抗）",
    description: "筛选在肿瘤细胞高表达、正常组织低表达且定位于细胞膜表面的蛋白，作为靶向治疗候选抗原。",
  },
  "cell-therapy-car-design": {
    title: "CAR 结构设计与 CRISPR 筛选复核（CAR-T）",
    description: "设计基于 scFv 的 CAR 载体（铰链区、跨膜区、共刺激域、信号域），并结合 T 细胞 CRISPR 敲除筛选结果评估靶点与功能基因。",
  },
  "cell-therapy-qc-scorecard": {
    title: "细胞治疗产品单细胞质控评分卡（CAR-T / CAR-NK / iPSC）",
    description: "对细胞治疗产品批次 scRNA-seq 进行放行质控评估：身份与纯度、残留多能性、脱靶谱系与成熟度，并生成评分卡。",
  },
  "chembl-hit-series-sar-docking": {
    title: "已知活性化合物系列分析与构效关系（SAR / 分子对接）",
    description: "按活性与效率排序 ChEMBL 苗头化合物，聚类划分化学系列，执行最大公共子结构与 R 基团分析并对代表分子进行对接。",
  },
  "chip-atlas-diff-analysis": {
    title: "两组 ChIP-seq / ATAC-seq 差异峰比较（ChIP-Atlas）",
    description: "比较两组表观基因组实验（处理组与对照组的 ChIP-seq、ATAC-seq、DNase-seq 或甲基化数据）的差异峰或差异甲基化区域。",
  },
  "chip-atlas-peak-enrichment": {
    title: "基因组区域在公共 ChIP-seq 峰集中的富集分析（ChIP-Atlas）",
    description: "检验一组基因组区域（差异峰或 SNP 位点等）在公共 ChIP-seq 峰集中的富集情况，识别关联转录因子或组蛋白修饰。",
  },
  "chip-atlas-target-genes": {
    title: "转录因子已知靶基因检索（ChIP-Atlas）",
    description: "从 ChIP-Atlas 获取转录因子在公共 ChIP-seq 实验中结合的靶基因，并标注结合强度与支持实验数。",
  },
  "clinical-trial-design-simulation": {
    title: "临床试验设计与把握度模拟（两臂确证性试验）",
    description: "计算两臂试验（生存、二分类或连续终点）所需样本量与检验效能，并模拟固定或适应性设计（期中分析、无效边界）。",
  },
  "clinical-variant-allelic-series": {
    title: "遗传变异临床意义与人群频率查询（ClinVar / gnomAD）",
    description: "查询目标基因或变异在 ClinVar 中的临床致病性分类及在 gnomAD 中的人群等位基因频率并整理汇总。",
  },
  "clinicaltrials-landscape": {
    title: "临床试验登记检索与格局综述（ClinicalTrials.gov）",
    description: "按适应症、干预措施或申办方检索 ClinicalTrials.gov 登记项目，统计分期、状态、申办方与入组规模。",
  },
  "coexpression-network": {
    title: "基因共表达网络与模块挖掘（WGCNA 方法）",
    description: "从 RNA-seq 表达矩阵构建基因共表达网络，识别功能模块、关联临床表型并筛选核心枢纽基因。",
  },
  "company-dossier": {
    title: "生物医药公司全景档案（团队、融资、管线与动态）",
    description: "按固定结构整理中英文生物医药公司档案，含临床管线表、融资历程与近期事件，并明确标注未查到项的检索范围。",
  },
  "consensus-disease-signature": {
    title: "跨队列一致性疾病表达特征（随机效应 Meta 分析）",
    description: "分别对多个独立表达队列做差异分析，再用随机效应模型合并，提取跨队列稳定一致的疾病基因特征。",
  },
  "database-query-tips": {
    title: "生物医学数据库工具调用通用规范",
    description: "稳定调用 biomni.tool.database 中各类 query_* 工具的实践要点及接口失败时的降级策略。",
  },
  "deconvolution-bulk-rnaseq": {
    title: "组织 Bulk RNA-seq 细胞比例反卷积分析",
    description: "利用单细胞参考谱估算 Bulk RNA-seq 样本中各类细胞的组成比例，并进行组间差异比较。",
  },
  "direction-of-effect-concordance": {
    title: "靶点作用方向评估：抑制还是激活？（多证据一致性）",
    description: "整合人类遗传学、功能筛选、药物作用机制与小鼠表型证据，判断目标靶点应采用抑制剂还是激动剂策略。",
  },
  "disease-progression-longitudinal": {
    title: "纵向多组学疾病进展轨迹重建",
    description: "基于同一患者群体的多次随访组学检测，重建疾病进展轨迹、时间依赖状态与患者异质性分型。",
  },
  "drug-bioactivity-chembl": {
    title: "靶点已知活性小分子检索（ChEMBL）",
    description: "检索 ChEMBL 中针对目标靶点活性最强的已测化合物（IC50、Ki 等），并计算其类药理化性质。",
  },
  "drug-repurposing-indication-expansion": {
    title: "老药新用与适应症拓展分析",
    description: "基于疾病表达特征逆转检索已上市或临床阶段药物，结合靶点证据与现有适应症提出可验证的新适应症候选。",
  },
  "drug-seq-analysis": {
    title: "药物高通量筛选转录组差异分析（DRUG-seq）",
    description: "对化合物处理后的梯度剂量转录组进行逐剂量差异表达分析，以溶媒对照为基线并用空对照控制假阳性。",
  },
  "elastic-net-biomarker-panel": {
    title: "弹性网络生物标志物组合筛选（嵌套交叉验证）",
    description: "使用 Elastic-Net 或 LASSO 逻辑回归筛选精简预测标志物组合，并通过嵌套交叉验证和独立队列检验泛化能力。",
  },
  "evidence-synthesis-meta-analysis": {
    title: "证据综合与 Meta 分析（森林图与异质性）",
    description: "将多项研究的效应量与标准误合并为固定或随机效应结果，输出森林图及异质性统计指标。",
  },
  "experimental-design-statistics": {
    title: "样本量与统计把握度计算",
    description: "计算两组连续变量比较、两比例比较或生存终点（风险比 HR）试验所需的样本量或事件数。",
  },
  "fine-mapping-susie": {
    title: "GWAS 位点精细定位分析（SuSiE）",
    description: "使用 SuSiE 对单个 GWAS 关联位点进行精细定位，给出各变异的后验纳入概率（PIP）与 95% 置信集合。",
  },
  "flow-cytometry-analysis": {
    title: "流式细胞术数据分析（FCS 文件）",
    description: "处理传统流式、质谱流式（CyTOF）或光谱流式 FCS 数据：荧光补偿、变换、设门、聚类与细胞群比例比较。",
  },
  "functional-enrichment-from-degs": {
    title: "差异基因通路功能富集分析（GO / KEGG / Reactome）",
    description: "对基因列表执行 GO、KEGG 或 Reactome 富集分析（Enrichr），输出统计结果表、条形图及规范统计学报告。",
  },
  "generative-molecule-design": {
    title: "靶点导向生成式小分子设计",
    description: "使用生成模型或片段组装围绕靶点活性、类药性、可合成性与新颖性提出候选分子，并按综合打分过滤。",
  },
  "genetic-constraint-gating": {
    title: "基因功能约束与敲除耐受性评估（gnomAD）",
    description: "利用 gnomAD 的 pLI、LOEUF 及错义/失活 Z 评分判断基因对功能缺失变异的敏感度，用于靶点安全与耐受性评估。",
  },
  "genetic-variant-annotation": {
    title: "遗传变异功能注释与临床意义解读",
    description: "针对单个或批量变异（rsID、HGVS、基因组坐标），查询功能后果、ClinVar 致病性、人群频率与基因约束指标。",
  },
  "grn-pyscenic": {
    title: "单细胞基因调控网络与 Regulon 分析（pySCENIC）",
    description: "使用 pySCENIC 从 scRNA-seq 推断转录因子调控网络，并计算每个细胞的 Regulon 活性得分。",
  },
  "gwas-to-function-twas": {
    title: "从 GWAS 位点定位候选致病基因（TWAS）",
    description: "结合 GTEx 或单细胞转录组预测模型，将 GWAS 统计信号映射到基因表达层面，定位与表型相关的候选因果基因。",
  },
  "immune-repertoire-airr": {
    title: "免疫组库分析（TCR-seq / BCR-seq）",
    description: "分析 10x V(D)J、immunoSEQ、MiXCR 或 AIRR 格式的 TCR/BCR 数据：克隆型、克隆扩增、多样性、共享 CDR3 与 V/J 基因使用。",
  },
  "journal-club-deck": {
    title: "文献精读与组会汇报 PPT（含论文原图）",
    description: "围绕单篇开放获取论文构建组会演示文稿：研究背景、科学问题、方法、论文核心原图解读、结论局限与讨论题。",
  },
  "knowledge-graph-target-reasoning": {
    title: "生物医学知识图谱靶点推理（多跳关联）",
    description: "从疾病出发，在生物医学知识图谱上通过多跳关联或随机游走排序候选靶点，并给出完整推理路径作为证据。",
  },
  "large-scale-virtual-screening": {
    title: "大规模基于结构的虚拟筛选（分子对接）",
    description: "针对目标蛋白结构对化合物库开展对接筛选，包含受体/配体准备、原配体重对接验证、打分排序与骨架聚类。",
  },
  "ligand-binding-mode-analysis": {
    title: "配体结合模式分析（共晶结构）",
    description: "基于 PDB 蛋白-配体共晶结构解析结合口袋残基、重原子接触、氢键与关键非共价相互作用。",
  },
  "literature-deep-review": {
    title: "审计级文献深度综述（逐条核验引文与证据表）",
    description: "撰写可审计的深度综述：获取全文、逐条对照原文核验引文、构建论断-证据映射表并排查文献矛盾点。",
  },
  "literature-preclinical": {
    title: "临床前证据综述（靶点与适应症）",
    description: "针对特定靶点与疾病，系统检索并按证据等级汇总体外实验、动物模型及人体研究数据。",
  },
  "literature-review": {
    title: "文献快速检索与核心要点汇总",
    description: "检索 PubMed 与预印本库，提炼核心研究结论并附可逐条点击核验的原始来源。",
  },
  "long-read-assembly": {
    title: "三代长读长基因组从头组装（ONT / PacBio）",
    description: "执行长读长测序数据从头组装，结合回比对率与 BUSCO 完整性指标评估并完成多轮基因组抛光。",
  },
  "long-read-structural-variants": {
    title: "三代长读长结构变异检测（ONT / PacBio）",
    description: "从比对后的长读长 BAM 文件检测缺失、插入、倒位与易位等结构变异，并合并验证两套检测工具结果。",
  },
  "mendelian-randomization-twosamplemr": {
    title: "两样本孟德尔随机化因果推断（TwoSampleMR）",
    description: "利用两个独立 GWAS 的遗传工具变量评估暴露因素对结局的因果效应，并执行多效性与敏感性检验。",
  },
  "methods-landscape-review": {
    title: "计算方法与生信工具横向对比选型",
    description: "对比解决同一问题的多种算法或软件包，结合场景适配度、发表证据、依赖复杂度与可用性给出选型建议。",
  },
  "microbiome-analysis": {
    title: "16S 微生物组两组比较分析",
    description: "基于 ASV/OTU 表计算 Alpha 与 Beta 多样性，综合多种差异丰度方法检验一致性，并可选进行功能预测。",
  },
  "microplate-layout-design": {
    title: "微孔板随机化实验布板设计（96 / 384 孔）",
    description: "生成 96 孔或 384 孔板随机布局：避开边缘效应孔、分散对照孔与重复孔，并导出标准布板表格。",
  },
  "molecular-property-admet": {
    title: "小分子理化性质与类药性计算（RDKit）",
    description: "由 SMILES 计算分子量、logP、氢键供受体、TPSA 与 QED，并对照 Lipinski、Veber 与 PAINS 规则标注警示。",
  },
  "multi-omics-integration": {
    title: "多组学联合整合分析（MOFA+ 因子分解）",
    description: "使用 MOFA+ 整合两层及以上组学数据，提取跨组学共享与层级特有潜在因子并解释驱动特征。",
  },
  "off-target-safety-pharmacology": {
    title: "小分子脱靶与安全药理学风险评估",
    description: "评估给定小分子在安全靶点面板（hERG、CYP 酶、5-HT2B、转运体等）上的潜在脱靶风险，并汇总计算预测与已知实测。",
  },
  "office-budget-workbook": {
    title: "Excel 预算、台账与数据汇总表（含动态公式）",
    description: "构建带实时联动公式的 Excel 工作簿：分项预算或进度台账、自动合计、数字格式与汇总图表。",
  },
  "office-calendar-events": {
    title: "文档日程提取与日历文件生成（.ics）",
    description: "从文档或消息中识别会议、截止日期与提醒事项，与用户逐项确认后生成可导入日历的标准 .ics 文件。",
  },
  "office-email-draft": {
    title: "科研与商务邮件草稿起草",
    description: "根据要点起草主题清晰、诉求明确、含时间节点的专业邮件或回复草稿（仅起草，绝不代发）。",
  },
  "office-fill-template": {
    title: "Word 模板占位符批量填充",
    description: "识别 Word 模板中的 {{占位符}}，向用户收集对应内容并填充至副本，同时列出仍留空的字段。",
  },
  "office-gov-document": {
    title: "规范公文起草与排版（Word）",
    description: "按照标准公文正文版式起草通知、请示、报告或函件，并使用 gov 规范样式生成 Word 文档。",
  },
  "office-meeting-minutes": {
    title: "会议纪要与行动项清单整理（Word）",
    description: "将会议记录或转写文本整理为规范 Word 纪要：参会人、议题、决议、含负责人与截止时间的行动表及待决问题。",
  },
  "office-presentation": {
    title: "逻辑清晰的演示文稿制作（PPTX）",
    description: "规划 PowerPoint 汇报主线，坚持每页一个核心论点，附数据来源与演讲备注并生成可编辑 PPT。",
  },
  "office-proofread": {
    title: "办公文档一致性与错误校对",
    description: "核查 Word、PPT 或 Excel 中的合计错误、日期/名称前后矛盾、编号错乱与无据论断，逐条给出修改建议。",
  },
  "office-proposal-plan": {
    title: "项目方案、立项建议书与可行性报告",
    description: "撰写结构完整的 Word 项目计划或可行性研究报告，配套分阶段进度表、预算表与风险清单。",
  },
  "office-read-and-summarise": {
    title: "Word / PPT / Excel / PDF 长文档阅读与结构化摘要",
    description: "分段精读用户上传的办公或 PDF 文件，输出含关键事实、日期、数据及缺失项的结构化摘要。",
  },
  "office-weekly-report": {
    title: "工作周报 / 日报生成（Word）",
    description: "生成规范 Word 工作周报或日报：本周完成、推进中事项、下周计划以及风险与待拍板决策。",
  },
  "omics-dataset-retrieval": {
    title: "公共组学数据集检索与筛选（GEO）",
    description: "按疾病、细胞类型或测序技术检索 GEO 数据集，逐一核查物种、样本量、数据类型及与研究问题的匹配度。",
  },
  "open-targets": {
    title: "疾病关联靶点排序（Open Targets）",
    description: "输入疾病名称获取 Open Targets 关联靶点清单、综合关联评分与头部候选，用于从疾病出发寻找药物靶点。",
  },
  "operate-a-desktop-app": {
    title: "本机桌面应用自动化操作（Windows）",
    description: "像人工一样操作本机软件：定位窗口、读取控件、按控件名点击输入并校验屏幕结果；遇发送/支付/删除/登录立即暂停。",
  },
  "parallel-queries": {
    title: "多基因/多变异并发批量查询",
    description: "当需要对多个基因、变异或关键词执行同类查询时，在单次代码中并发调用以大幅缩短总耗时。",
  },
  "pcr-primer-design": {
    title: "PCR 引物设计（Primer3）",
    description: "基于目标 DNA 序列（可限定扩增区间）用 Primer3 设计引物对，输出 Tm、GC 含量与产物长度。",
  },
  "pharmacovigilance-ae-signal-detection": {
    title: "药物不良事件信号检测（openFDA FAERS）",
    description: "调用 openFDA 获取目标药物最高频上报的不良反应及报告例数，并客观说明自发呈报系统的局限性。",
  },
  "phylo-create-skill": {
    title: "科研技能编写与修订规范",
    description: "按标准格式编写或优化技能文档：YAML 元信息、适用边界、执行步骤、质量门禁与输出约定。",
  },
  "pipeline-from-analysis": {
    title: "将分析流程转化为可复现流水线（Nextflow）",
    description: "把已完成的分析脚本、Notebook 或会话记录重构为符合 nf-core 风格的可复现 Nextflow 流水线。",
  },
  "pipeline-hpc-validate": {
    title: "流水线交付前 HPC 合规预检",
    description: "在将 Nextflow 流水线交付集群前，执行本地结构与配置分层检查，并在 HPC 上运行一次受控测试。",
  },
  "pipeline-module-author": {
    title: "为 Nextflow 流水线新增标准模块（nf-core 规范）",
    description: "遵循 nf-core 规范向流水线添加模块：复用离线索引中的官方模块或创建新模块脚手架并编写测试。",
  },
  "pkpd-pharmacometrics": {
    title: "群体药代动力学与药效学建模（PK/PD）",
    description: "对血药浓度-时间数据拟合房室 PK 模型（清除率、协变量），通过视觉预测检验（VPC）评估并按需耦合 PD 终点。",
  },
  "polygenic-risk-score-prs-catalog": {
    title: "多基因风险评分计算（PGS Catalog）",
    description: "从 PGS Catalog 获取表型权重文件，对个体基因型进行等位基因对齐、计算多基因风险评分并做人群分布比较。",
  },
  "pooled-crispr-screens": {
    title: "混合 CRISPR 筛选数据分析（Bulk / Perturb-seq）",
    description: "分析混合 CRISPR 筛选的 sgRNA 计数（Bulk）或 Perturb-seq 单细胞向导-转录组数据，定位影响表型的关键基因。",
  },
  "protein-structure-prediction": {
    title: "蛋白序列、结构域与已解析三维结构查询",
    description: "整合 UniProt 蛋白注释、InterPro 结构域与 PDB 已解析晶体/电镜结构信息（仅查询已有结构，不执行从头预测）。",
  },
  "proteomics-diff-exp": {
    title: "质谱蛋白质组学差异表达分析",
    description: "对质谱 PSM 或蛋白丰度矩阵执行差异分析，结合肽段数进行方差估计并完成多重检验校正。",
  },
  "rare-disease-case-prioritization": {
    title: "罕见病个案候选致病基因排序",
    description: "针对单例罕见病患者，综合变异致病性、表型匹配度、基因约束与文献数据库证据对候选致病基因排序。",
  },
  "real-world-evidence": {
    title: "真实世界证据队列研究（EHR / 医保数据）",
    description: "基于结构化电子病历或理赔数据开展队列研究：诊断码纳排、基线特征 Table 1、治疗模式、KM 曲线与 Cox 回归。",
  },
  "regvelo": {
    title: "RegVelo 调控型 RNA 速率分析（HPC 流程）",
    description: "基于剪接数据用 RegVelo 推断调控型 RNA 速率、细胞命运走向与转录因子扰动效应（通常在集群运行）。",
  },
  "report-with-charts": {
    title: "带图表与核查表的科研分析报告生成",
    description: "将检索与分析结果整理为包含高清图表、核查汇总表与完整来源清单的正式科研报告。",
  },
  "rnaseq-fastq-to-counts": {
    title: "Bulk RNA-seq 从原始 FASTQ 到表达计数矩阵",
    description: "使用 STAR 或 Salmon 将原始 FASTQ 文件（或 SRA/ENA/GEO 编号）处理为可直接用于差异分析的基因计数矩阵。",
  },
  "scaffold-and-ring-systems-analysis": {
    title: "化合物骨架与环系多样性统计（Bemis-Murcko）",
    description: "使用 RDKit 统计化合物库中的骨架、通用骨架与环系分布，用于评估化学多样性与划分先导系列。",
  },
  "scatac-multiome-analysis": {
    title: "单细胞 ATAC 与多组学分析（snATAC / 10x Multiome）",
    description: "处理 scATAC-seq 或 10x Multiome 数据：片段质控、LSI 降维聚类、MACS3 峰识别、基因活性评分与差异可及性分析。",
  },
  "scrna-disease-drug-discovery": {
    title: "从疾病单细胞图谱到药物靶点优先级排序",
    description: "结合疾病单细胞病理状态与人类遗传学证据，综合筛选并排序具有治疗潜力的候选药物靶点。",
  },
  "scrna-trajectory-inference": {
    title: "单细胞分化轨迹与方向推断（拟时序 / RNA 速率）",
    description: "从单细胞数据推断细胞分化或疾病演进轨迹：拟时序、分支结构、终末状态及 RNA 速率方向。",
  },
  "scrnaseq-scanpy-core-analysis": {
    title: "单细胞 RNA-seq 核心分析流程（Scanpy）",
    description: "对原始单细胞计数矩阵完成质控、标准化、高变基因、PCA、UMAP、Leiden 聚类及各群标志基因鉴定。",
  },
  "scrnaseq-seurat-core-analysis": {
    title: "单细胞 RNA-seq 核心分析流程（Seurat / R）",
    description: "使用 R 语言 Seurat 执行完整 scRNA-seq 分析：质控、标准化、批次整合、聚类、标志基因与细胞类型注释。",
  },
  "sgrna-design": {
    title: "CRISPR sgRNA 设计（敲除 / CRISPRi / CRISPRa）",
    description: "为目标基因设计 sgRNA：优先参考 Addgene 与文献已验证序列，结合算法打分并评估潜在脱靶位点。",
  },
  "signature-response-enrichment": {
    title: "基因特征治疗响应动态富集分析（GSVA）",
    description: "计算治疗前后样本的基因特征活性（GSVA/ssGSEA），比较应答者与无应答者在治疗过程中的动态变化。",
  },
  "signature-reversal-lincs": {
    title: "基因表达特征逆转小分子筛选（LINCS L1000 / CMap）",
    description: "将上下调基因特征与 LINCS L1000 化合物扰动谱比对，筛选能够逆转或模拟目标表达特征的小分子。",
  },
  "single-cell-annotation": {
    title: "单细胞 RNA-seq 细胞类型注释（最佳实践）",
    description: "综合标志基因、自动分类器与参考图谱映射交叉注释细胞分群，并量化报告每个注释标签的置信度。",
  },
  "single-cell-census-query": {
    title: "公共单细胞图谱检索与伪批量比较（CELLxGENE Census）",
    description: "在 CZ CELLxGENE Census 中查询目标基因的跨细胞类型表达，或执行供体水平的疾病-对照伪批量比较。",
  },
  "single-cell-multimodal-integration": {
    title: "配对 CITE-seq 多模态整合（RNA + 表面蛋白）",
    description: "联合分析 CITE-seq 的转录组与抗体标签（ADT）数据：分模态质控、dsb/CLR 标准化、WNN 加权最近邻整合与差异蛋白分析。",
  },
  "spatial-transcriptomics": {
    title: "空间转录组学分析（Visium 与 Xenium）",
    description: "针对斑点级 Visium 与单细胞级 Xenium 提供独立工作流，完成质控、空间聚类与空间高变基因鉴定。",
  },
  "survival-analysis-clinical": {
    title: "临床生存分析（Kaplan-Meier / Log-Rank / Cox）",
    description: "基于含随访时间、结局事件与分组协变量的临床表，绘制 KM 曲线、执行 Log-Rank 检验并拟合 Cox 比例风险模型。",
  },
  "target-assessment": {
    title: "药物靶点综合评估（关联、成药性、表达与基因约束）",
    description: "一站式汇总单个基因的 Open Targets 疾病关联、成药性、GTEx 组织表达、gnomAD 失活约束与蛋白互作，列出证据与风险。",
  },
  "target-tractability-druggability": {
    title: "靶点成药性与药物形态评估（Open Targets）",
    description: "评估人类靶点适配的药物形式（小分子、抗体、PROTAC 等），并统计已知上市药物与临床候选数量。",
  },
  "targeted-degrader-design": {
    title: "靶向蛋白降解剂（PROTAC）设计与初筛",
    description: "面向目标蛋白设计双功能降解剂：选择 E3 连接酶（CRBN/VHL）、配体出口位点与连接子，并核查类药性与组装可行性。",
  },
  "tissue-expression-specificity": {
    title: "靶点组织表达特异性评估（GTEx）",
    description: "查询目标基因在 GTEx v10 各正常组织中的中位 TPM 表达，评估靶点组织富集度与潜在在靶毒性风险。",
  },
  "tooluniverse-tool-guide": {
    title: "ToolUniverse 科学工具库调用指南",
    description: "检索并调用约 2,700 个持续维护的生物、化学与临床数据库 API 工具，替代易出错的网页抓取。",
  },
  "tusoai": {
    title: "基于 TusoAI 外部 API 的计算方法自动迭代",
    description: "使用外部 TusoAI API Key 进行高速算法迭代：评估器一致性校验、断点续跑、多机搜索与历史复盘。",
  },
  "tusoskill": {
    title: "本地计算方法自主迭代优化（无外部 API）",
    description: "无需外部 API 或 GPU，利用本地基准测试与检查点迭代改进算法，严防过拟合并保留可复现记录。",
  },
  "upstream-regulator-analysis": {
    title: "上游转录调控因子分析（ChIP-Atlas + 差异基因）",
    description: "结合 ChIP-Atlas 结合证据与差异表达基因列表，推断可能驱动表达变化的上游关键转录因子。",
  },
  "variant-calling-from-sequencing": {
    title: "测序数据胚系与体细胞变异检测（SNV / Indel）",
    description: "从 FASTQ 或 BAM 文件完成比对、去重，使用 GATK 或 DeepVariant 检测 SNV/Indel 并执行过滤与一致性评估。",
  },
  "virtual-cell-perturbation": {
    title: "虚拟细胞模型基因扰动响应预测（CRISPR）",
    description: "使用 scGPT 或 GEARS 等虚拟细胞模型预测基因敲除后的单细胞转录组响应，并与 Perturb-seq 数据对标评估。",
  },
  "figure-style-composer": {
    title: "顶刊级多面板科研图表编排（Nature / Cell / Science 规范）",
    description: "按顶刊排版规范制作多面板生物医学图表：色盲友好 Okabe-Ito 配色、无重叠排版、精确统计学标注及 300 DPI 矢量与高清导出。",
  },
  "indication-dossier": {
    title: "靶点与适应症尽职调查全景档案（遗传、临床与药理）",
    description: "并行整合 OpenTargets/ClinVar/gnomAD 遗传证据、ClinicalTrials.gov 临床管线、ChEMBL/openFDA 药理数据与 DOI 核验文献，输出结构化靶点决策档案。",
  },
  "office-docx-pro": {
    title: "专业 Word 文档编排与 OOXML 无损修订（.docx）",
    description: "基于 python-docx 与最小范围 OOXML 规范创建、修订与校验复杂 Word 科研文稿与报告，完整保留样式、表格、批注与修订结构。",
  },
  "office-pptx-pro": {
    title: "科研与汇报级 PowerPoint 演示文稿生成（.pptx）",
    description: "基于 python-pptx 构建 16:9 高颜值科研组会与管线汇报 PPT，自动嵌入 300 DPI 高清图表、保留模板母版并做防重叠排版校验。",
  },
  "office-xlsx-pro": {
    title: "公式校验级 Excel 分析工作簿构建（.xlsx）",
    description: "基于 openpyxl / XlsxWriter 构建多工作表科研与数据提取工作簿，内置动态 Excel 公式、条件格式、嵌入式图表与独立重算校验。",
  },
  "referee-review-prose": {
    title: "审稿人级文献综合综述与学术润色（引文图谱 + 撤稿核验）",
    description: "采用渐进式检索（轻量初检→双向引文图谱扩展→批量 DOI 撤稿核验→PDF 按章节精读），撰写逻辑连贯的审稿人级分析性学术综述。",
  },
  "word-revision-with-the-researcher": {
    title: "人机协作 Word 文稿修订与批注审阅",
    description: "直接对接科研人员打开的 Word 文档：读取批注与修订，以修订追踪模式完成修改、逐条回复批注并保留待决事项。",
  },
};

export function skillTitle(id: string, fallback: string, lang: Lang): string {
  return lang === "zh" ? (SKILLS_ZH[id]?.title ?? fallback) : fallback;
}

export function skillDescription(id: string, fallback: string, lang: Lang): string {
  return lang === "zh" ? (SKILLS_ZH[id]?.description ?? fallback) : fallback;
}

export function skillSearchText(id: string, title: string, description: string, category: string): string {
  const zh = SKILLS_ZH[id];
  return zh ? `${title} ${description} ${zh.title} ${zh.description} ${id} ${category}` : `${title} ${description} ${id} ${category}`;
}
