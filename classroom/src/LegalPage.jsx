import React, { useEffect } from 'react';
import { ArrowLeft, ArrowUp, BookOpen, CaretRight, FileText, Info, LockKey, Scales, ShieldCheck, UsersThree } from '@phosphor-icons/react';
import { ClassroomHeader } from './ClassroomHeader.jsx';
import { PageHeader } from './PageLayout.jsx';
import { ClassroomFooter } from './ClassroomFooter.jsx';
import { useCloudState, localDay } from './useCloudState.js';
import { tr, useLanguage } from './language.js';
import './legal-page.css';

const assets = import.meta.env.BASE_URL + 'assets/';

const SECTIONS = [
  {
    id: 'terms',
    hash: 'terms',
    Icon: FileText,
    label: '用户服务协议',
    shortDesc: '服务许可、账号安全、使用规范、责任边界与争议解决',
    version: 'v1.0',
    updated: '2026 年 11 月 29 日',
    blocks: [
      {
        id: 'terms-1',
        title: '1. 协议的接受与适用范围',
        paragraphs: [
          '本《用户服务协议》（以下简称“本协议”）由谱芽岛平台运营方（以下简称“谱芽岛”或“我们”）与使用谱芽岛网站（puyadao.top）、在线跟弹练习工具、AI 识谱与转谱工作台及音乐社区服务的所有自然人或机构（以下简称“您”或“用户”）共同缔结。',
          '在您注册账号、登录使用或以游客身份访问谱芽岛的任何功能前，请务必审慎阅读并充分理解本协议全部条款，特别是涉及免除或限制责任、知识产权归属、账号安全及争议解决的条款。您点击同意、完成注册或继续使用本平台服务，即视为您已阅读并同意受本协议及相关附属政策的法律约束。',
        ],
      },
      {
        id: 'terms-2',
        title: '2. 服务内容与使用许可',
        paragraphs: [
          '谱芽岛向用户提供包括但不限于：乐谱检索与在线浏览、交互式吉他六线谱与五线谱跟弹练习、节拍器与变速试听、基于音频文件或公开视频链接的 AI 识谱与指弹编配、云端转谱工作台在线编辑、个人收藏夹管理以及音乐演奏社区交流等服务。',
          '在您遵守本协议的前提下，我们授予您一项有限的、非独占的、不可转让的、可撤销的个人非商业使用许可，允许您通过合法浏览器访问和使用谱芽岛提供的在线功能。未经我们书面授权，您不得将本平台服务用于任何商业转售、批量分发或镜像托管。',
        ],
      },
      {
        id: 'terms-3',
        title: '3. 账号注册、认证与安全责任',
        paragraphs: [
          '您可以以访客身份浏览公开页面；当您使用云端收藏同步、AI 转谱任务管理、发布编配或参与社区互动时，需通过 Google 第三方登录或经验证的电子邮箱与密码完成账号登录。',
        ],
        list: [
          '真实性与资格：您应保证注册及绑定信息（包括邮箱地址、手机号及昵称）的真实性与合法性；若您未满所在司法管辖区的法定成年年龄，请在法定监护人的陪同与同意下阅读本协议并使用本服务。',
          '登录持久化：开启「记住我」选项将在当前浏览器中持久保存认证状态；未开启时仅在当前会话内有效。请勿在公共或共享设备上启用持久登录。',
          '安全保管义务：您须妥善保管账号凭据、密码及已绑定的验证方式。因您自身保管不善、共享账号或设备遗失导致的一切操作行为与损失，由您自行承担；如发现异常登录，请立即修改密码并联系我们处理。',
        ],
      },
      {
        id: 'terms-4',
        title: '4. 用户行为规范与禁止事项',
        paragraphs: [
          '您承诺依法合规使用谱芽岛，并不得从事以下任何损害平台、其他用户或第三方合法权益的行为：',
        ],
        list: [
          '干扰与滥用技术资源：不得使用自动化脚本、爬虫、批量并发程序抓取曲谱或社区数据，不得恶意刷取 AI 转谱云端 GPU 算力，或试图探测、绕过任何权限校验与安全防护机制。',
          '逆向工程与未授权衍生：不得对本平台的网页代码、音频合成引擎、API 接口或专有算法进行反编译、反向工程、恶意篡改或搭建仿冒站点。',
          '违规内容传播：不得上传、发布或传播包含违法违规、恶意软件、木马病毒、欺诈钓鱼、侵犯他人著作权/肖像权/隐私权或其他合法权益的文件、链接与文字。',
          '破坏社区秩序：不得注册批量虚假账号、刷赞刷评论、冒充官方人员或其他创作者、发布未经许可的商业广告或骚扰他人。',
        ],
      },
      {
        id: 'terms-5',
        title: '5. 用户生成内容（UGC）与授权',
        paragraphs: [
          '您在谱芽岛上创作、编辑并主动公开发布的吉他编配版本、帖子、演奏心得、评论与封面素材（统称“用户内容”），其依法享有的知识产权仍归您或原权利人所有。',
          '为确保谱芽岛能够正常存储、渲染并向其他学习者展示您主动公开的内容，您同意自公开发布之日起，授予谱芽岛一项全球范围内、免费、非独占、可转授权（仅限于提供基础设施服务的云托管与加速服务商）的许可，允许我们在平台内展示、缓存、适配多端排版及进行合理的站内推荐。您随时可以删除您发布的公开内容，删除后该许可将在合理技术周期内终止（已依法备份的日志除外）。',
        ],
      },
      {
        id: 'terms-6',
        title: '6. 免费服务与未来增值功能说明',
        paragraphs: [
          '谱芽岛当前向注册用户免费提供基础曲谱浏览、跟弹练习与一定额度的 AI 识谱功能。为保障服务稳定性与算力公平分配，我们有权对单次上传文件大小、音频时长、并发任务数或每日转谱次数设置合理配额。',
          '若谱芽岛未来推出高级会员、云端算力包或其他付费增值服务，我们将在您购买前以显著方式明示收费标准、服务期限、续费方式与退款规则，并经您明确确认后方才生效，绝不进行未经授权的扣费。',
        ],
      },
      {
        id: 'terms-7',
        title: '7. 服务的变更、中断与违规处置',
        paragraphs: [
          '我们有权根据技术演进与业务规划，对谱芽岛的功能界面、支持的音频格式、AI 模型版本及服务规则进行升级、调整或维护；对于可能显著影响用户权益的变更，我们将提前通过站内公告或邮件予以通知。',
          '若您违反本协议或相关政策，谱芽岛有权视情节轻重独立采取以下一项或多项措施：发出警告、隐藏或删除违规内容、限制 AI 识谱或社区发帖权限、暂时冻结账号或永久终止服务，并保留依法追究法律责任的权利。',
        ],
      },
      {
        id: 'terms-8',
        title: '8. 免责声明与责任限制',
        list: [
          '按现状提供：在适用法律允许的最大范围内，谱芽岛服务按“现状”和“现有可用”基础提供，不作任何明示或默示的适销性、特定用途适用性或绝对无错误的担保。',
          '不可抗力与第三方故障：因自然灾害、基础网络故障、云服务商或第三方身份认证服务中断、政策调整等超出我们合理控制范围的原因导致的服务中断或数据延迟，我们将在合理范围内尽力恢复，但不承担由此产生的间接损失赔偿责任。',
          '外部链接：平台中可能包含指向第三方网站（如外部视频平台）的链接，该等网站由第三方独立运营并承担责任，谱芽岛不对其内容、可用性或隐私实践作出担保。',
        ],
      },
      {
        id: 'terms-9',
        title: '9. 协议的修改与通知',
        paragraphs: [
          '随着法律法规变化及产品功能迭代，我们可能不时修订本协议。修订后的协议将在本页面发布并更新顶部的“生效日期”；若涉及您的重大权利义务变更，我们还将通过站内显著提示或绑定的电子邮箱向您发送通知。',
          '若您在修订后的协议生效后继续访问或使用谱芽岛服务，即表示您已充分阅读并接受修订后的全部内容；如您不同意修改内容，请立即停止使用本服务并可申请注销账号。',
        ],
      },
      {
        id: 'terms-10',
        title: '10. 适用法律、争议解决与联系我们',
        paragraphs: [
          '本协议的订立、效力、解释、履行与争议解决均适用中华人民共和国法律（不含冲突法规则）；若您位于其他司法管辖区，本协议不影响您依据当地强制性消费者保护法律所享有的法定权利。因本协议引起的或与本协议有关的任何争议，双方应首先通过友好协商解决；协商不成的，任一方可向平台运营方所在地有管辖权的人民法院提起诉讼。',
          '如本协议中任何条款被认定为无效或不可执行，该条款应在最小必要范围内被修改或剔除，且不影响其余条款的完整法律效力。如您对本协议有任何疑问、意见或投诉，请发送邮件至 support@puyadao.top 与我们联系。',
        ],
      },
    ],
  },
  {
    id: 'privacy',
    hash: 'privacy',
    Icon: ShieldCheck,
    label: '隐私政策',
    shortDesc: '信息收集范围、本地存储隔离、音频处理与用户数据权利',
    version: 'v1.0',
    updated: '2026 年 11 月 29 日',
    blocks: [
      {
        id: 'privacy-1',
        title: '1. 我们收集的信息及使用目的',
        paragraphs: [
          '谱芽岛高度重视您的个人隐私与数据安全。我们遵循“合法、正当、必要、透明”的原则，仅在实现产品核心功能所需的最小范围内收集和使用以下信息：',
        ],
        list: [
          '账号与身份信息：当您通过 Google 或邮箱/密码登录时，我们收集您的唯一用户标识（UID）、显示昵称、电子邮箱地址、头像链接及认证时间，用于创建与维护您的个人账号。',
          '学习与交互记录：您主动收藏的乐谱、练习打卡日期、已完成的入门步骤、在工作台保存的个人编配版本，以及您在社区发布的帖子、回复与点赞记录。',
          'AI 识谱输入内容：您主动上传的音频文件或提交的视频链接，仅用于执行音频解析、声部分离、六线谱生成及供您本人在工作台对照试听。',
          '基础运维日志：为保障服务稳定与防止接口滥用，服务端可能记录必要的请求时间戳、状态码、错误堆栈及限流计数，不用于跨站广告追踪。',
        ],
      },
      {
        id: 'privacy-2',
        title: '2. Cookie、本地存储与账号隔离',
        paragraphs: [
          '谱芽岛使用浏览器本地存储（LocalStorage / SessionStorage / IndexedDB）及必要的身份验证 Cookie，以维持登录会话、提升页面响应速度并保存您的个性化偏好。',
          '以下偏好与轻量记录按账号 UID 隔离存储于您当前使用的浏览器本地：搜索历史、最近浏览记录、自定义收藏夹、本地上传的个人头像、本机登录记录以及显示偏好（浅色/深色/跟随系统主题、阅读字号、减弱动效）。清除浏览器缓存、更换设备或使用隐私浏览模式会清除上述本地数据，但不会影响您已同步至云端的收藏与账号核心信息。',
        ],
      },
      {
        id: 'privacy-3',
        title: '3. 上传音频与云端计算数据的处理',
        paragraphs: [
          '您上传至 AI 识谱的音频文件将通过加密通道传输至我们的转谱计算服务。音频数据仅用于完成您的转谱请求及工作台内的原曲对照回放；未经您的明确主动操作（例如手动点击发布编配至公共曲库），您的私有转谱任务及原始音频不会对其他用户公开。',
          '对于已完成处理且无需长期留存的中间计算缓存与临时分轨文件，系统将按定期清理策略自动清除，以减少不必要的数据留存风险。',
        ],
      },
      {
        id: 'privacy-4',
        title: '4. 信息共享、委托处理与第三方服务',
        paragraphs: [
          '我们承诺绝不向任何第三方出售您的个人信息，亦不在本平台植入第三方跨站行为广告追踪脚本。我们仅在以下明确必要情形下共享或委托处理有限数据：',
        ],
        list: [
          '基础设施与认证服务商：我们使用 Firebase Authentication 提供安全的身份认证与账号绑定服务，并使用合规的云端主机与 GPU 算力节点运行音频转录服务。上述服务商仅在履行技术委托职责范围内接触必要数据，并受严格的数据保密义务约束。',
          '法定合规要求：在适用法律法规明确要求、或响应司法机关/行政执法部门依法出具的强制性文书时，我们将在法定范围内配合提供必要信息。',
        ],
      },
      {
        id: 'privacy-5',
        title: '5. 数据存储期限与安全保护措施',
        paragraphs: [
          '我们仅在您使用谱芽岛服务期间及法律法规要求的最短必要期限内保留您的个人数据。我们采用全站 HTTPS/TLS 传输加密、最小权限访问控制、按 UID 严格隔离读写权限等行业通行安全措施，防止数据遭到未经授权的访问、篡改、泄露或损毁。',
          '如不幸发生影响您个人信息安全的事件，我们将按照法律法规要求启动应急预案，并在合理时间内通过站内通知或电子邮件告知您事件基本情况、已采取的处置措施及自我保护建议。',
        ],
      },
      {
        id: 'privacy-6',
        title: '6. 您的个人信息权利',
        paragraphs: [
          '您对自己的个人信息享有充分的知情权与控制权，可随时通过以下方式行使：',
        ],
        list: [
          '查询与更正：在「账号设定」中随时查看并修改显示昵称、头像、绑定的邮箱/手机号及登录密码。',
          '清除本地记录：在搜索栏、最近浏览或收藏管理中随时删除单条或全部历史记录。',
          '退出与撤回：随时退出当前账号，或在 Google 账号安全中心撤销对谱芽岛的第三方登录授权。',
          '账号注销与数据删除：如需永久注销账号并清除云端关联数据，请使用注册邮箱发送申请至 privacy@puyadao.top，我们将在核验身份后的 15 个工作日内完成处理。',
        ],
      },
      {
        id: 'privacy-7',
        title: '7. 未成年人隐私保护',
        paragraphs: [
          '我们非常重视未成年人的个人信息保护。未满所在地区法定年龄的未成年人应在监护人阅读并同意本隐私政策后使用谱芽岛。若监护人发现未成年人在未经同意的情况下向我们提供了个人信息，请及时联系 privacy@puyadao.top，我们将尽快核实并删除相关数据。',
        ],
      },
      {
        id: 'privacy-8',
        title: '8. 跨境数据传输说明',
        paragraphs: [
          '鉴于谱芽岛部分身份认证与云端计算基础设施可能部署在您所在国家或地区以外的服务器节点，您在使用本服务时产生的数据可能涉及跨境传输。我们将采取加密传输与合同约束等必要安全措施，确保您的个人信息获得与本政策一致的保护水平。',
        ],
      },
      {
        id: 'privacy-9',
        title: '9. 隐私政策的更新与联系方式',
        paragraphs: [
          '我们可能随产品功能升级适时更新本隐私政策，并在页面显著位置标明最新生效日期。如您对本隐私政策或数据保护实践有任何疑问、建议或投诉，请联系隐私保护专属邮箱：privacy@puyadao.top。',
        ],
      },
    ],
  },
  {
    id: 'copyright',
    hash: 'copyright',
    Icon: Scales,
    label: 'AI 识谱与版权声明',
    shortDesc: '上传授权保证、AI 谱面准确度边界与侵权通知处理流程',
    version: 'v1.0',
    updated: '2026 年 11 月 29 日',
    blocks: [
      {
        id: 'copyright-1',
        title: '1. 平台知识产权归属',
        paragraphs: [
          '谱芽岛网站及关联服务中的全部视觉设计、品牌名称与徽标、手绘插画素材、网页源代码、谱面排版引擎、音频合成程序及官方编配内容，其著作权、商标权及其他知识产权均归谱芽岛或相应合法权利人所有。未经书面许可，任何组织或个人不得复制、镜像、抓取、篡改或用于商业用途。',
        ],
      },
      {
        id: 'copyright-2',
        title: '2. 用户上传音频的权利保证',
        paragraphs: [
          '在使用 AI 识谱功能上传本地音频文件或粘贴外部视频链接时，您声明并保证：您对所提交的音频拥有合法著作权或已获得权利人的充分授权，或者您的使用严格限定在适用著作权法所允许的个人学习、研究、欣赏及练习等合理使用范围内。',
          '您不得利用本平台向公众非法分发受版权保护的原曲录音文件。因您上传或公开发布未经授权的内容引发的任何版权主张、索赔或法律纠纷，由您独立承担全部责任。',
        ],
      },
      {
        id: 'copyright-3',
        title: '3. AI 生成乐谱的辅助参考性质',
        paragraphs: [
          '谱芽岛 AI 识谱生成的吉他六线谱、和弦走向、调性速度估计及指弹技巧标记（如击弦、勾弦、滑音与分解和弦）均由深度学习音频模型与自动化编配算法推导生成。受原曲多轨混音复杂度、人声叠唱、现场环境噪音及特殊调弦等因素影响，生成结果可能存在个别音高偏差、节奏误差或指法把位不够舒适的情况。',
          '因此，AI 生成的乐谱仅作为个人学习与扒谱的辅助参考工具，不构成专业出版级精确乐谱的保证。我们建议您在转谱工作台中对照原曲逐句试听并手动精修后再用于练习或对外分享。',
        ],
      },
      {
        id: 'copyright-4',
        title: '4. 音频格式与 DRM 合规边界',
        paragraphs: [
          '谱芽岛尊重数字版权管理（DRM）机制。我们仅对公开通用音频格式（如 MP3、FLAC、WAV、M4A、OGG、APE）及部分公开算法可解析的离线音频容器提供兼容读取；我们不提供任何破解付费墙、绕过在线流媒体加密限制或非法解密受 DRM 保护文件的工具与服务。请您仅使用通过合法渠道获取的音频文件。',
        ],
      },
      {
        id: 'copyright-5',
        title: '5. 社区编配作品的署名与转载规则',
        paragraphs: [
          '在谱芽岛社区发布个人编配或改编的乐谱时，发布者应如实填写原曲歌名、原唱/词曲作者以及编配者署名，严禁将他人原创编配据为己有或隐去原作者信息。其他用户在引用、翻弹或二次改编社区编配作品时，应尊重原编配者的署名权，未经许可不得将社区内他人分享的乐谱用于商业售卖。',
        ],
      },
      {
        id: 'copyright-6',
        title: '6. 侵权通知与“通知—删除”处理流程',
        paragraphs: [
          '谱芽岛坚决尊重词曲作者、表演者、唱片公司及独立编配者的合法知识产权。若您认为本平台上任何用户发布的内容侵犯了您的著作权或其他合法权益，请向 copyright@puyadao.top 提交书面侵权通知，并附带以下材料：',
        ],
        list: [
          '权利人的身份证明或合法授权委托书，以及有效联系方式（姓名、邮箱或电话）。',
          '主张权利的作品权属证明材料（如著作权登记证书、首发证明或授权合同）。',
          '涉嫌侵权内容在谱芽岛的具体页面链接（URL）或曲目/帖子标识，以及侵权事实说明。',
          '关于通知内容真实性及承担虚假通知法律责任的书面声明。',
        ],
      },
      {
        id: 'copyright-7',
        title: '7. 反通知机制与重复侵权处置',
        paragraphs: [
          '我们在收到符合要求的有效侵权通知后，将在合理时间内采取下架、断开链接或屏蔽措施，并通知相关内容发布者。若发布者认为其内容未构成侵权，可提交书面反通知及合法授权证明申请恢复。对于经核实存在多次或恶意侵权行为的账号，谱芽岛有权限制其发布功能直至永久封禁账号。',
        ],
      },
    ],
  },
  {
    id: 'community-rules',
    hash: 'community-rules',
    Icon: UsersThree,
    label: '社区互动规范',
    shortDesc: '友善交流、原创尊重、反广告作弊与违规梯度处置',
    version: 'v1.0',
    updated: '2026 年 11 月 29 日',
    blocks: [
      {
        id: 'community-1',
        title: '1. 社区倡导与鼓励的内容',
        paragraphs: [
          '谱芽岛社区致力于打造温暖、真诚、互助的音乐练习交流空间。我们诚挚鼓励以下高质量互动：',
        ],
        list: [
          '分享真实的练琴打卡、演奏片段、翻弹作品以及从零基础起步的成长记录。',
          '针对节奏练习、和弦转换、指弹编配和转谱精修技巧提出具体问题或提供耐心解答。',
          '对其他学习者的作品给予善意、具体且具建设性的反馈，尊重不同水平阶段的学习者。',
        ],
      },
      {
        id: 'community-2',
        title: '2. 严禁发布的内容红线',
        list: [
          '违反国家法律法规、危害公共安全、宣扬暴力恐怖或低俗色情的内容。',
          '人身攻击、恶意嘲讽初学者、挑起群体对立、辱骂诋毁他人或泄露他人个人隐私（人肉搜索）的行为。',
          '散布虚假信息、医疗/金融诈骗链接或诱导用户脱离平台进行高风险交易的内容。',
        ],
      },
      {
        id: 'community-3',
        title: '3. 反垃圾广告与反作弊准则',
        paragraphs: [
          '未经谱芽岛书面许可，禁止在讨论区、评论区、个人简介或乐谱说明中发布商业引流广告、微商推广、卖课刷屏、二维码导流或与音乐学习无关的重复灌水内容。同时禁止使用脚本或马甲账号恶意刷赞、刷收藏、刷练习次数或干扰正常排序。',
        ],
      },
      {
        id: 'community-4',
        title: '4. 作品署名与诚信要求',
        paragraphs: [
          '发布翻弹作品、演示音频或社区编配时，请如实说明演奏方式与编配来源，不得盗用他人演奏视频冒充本人录制，不得将未经审核的原始 AI 初稿伪装成“官方精校谱”或他人付费作品进行误导性标注。',
        ],
      },
      {
        id: 'community-5',
        title: '5. 举报机制与违规梯度处置',
        paragraphs: [
          '如您在浏览社区时发现违规内容，欢迎通过邮件 support@puyadao.top 向我们反馈（请注明相关曲目或讨论标题）。我们将依据违规性质与影响范围采取梯度处置措施：首次轻微违规予以提醒或折叠/删除内容；屡次违规或造成恶劣影响者，将采取短期禁言、取消发布权限直至永久封禁账号的处理。',
        ],
      },
      {
        id: 'community-6',
        title: '6. 申诉与人工复核',
        paragraphs: [
          '如果您认为自己的内容或账号被误判处置，可在收到处理结果后的 7 个自然日内通过注册邮箱向 support@puyadao.top 提交申诉说明及补充材料，我们将在核实后及时反馈复核结果并恢复确属误判的权益。',
        ],
      },
    ],
  },
];

const resolveSection = hash => {
  const clean = (hash || '').replace(/^#/, '').split('?')[0];
  return SECTIONS.find(item => item.hash === clean) || SECTIONS[0];
};

export default function LegalPage({ hash }) {
  useLanguage();
  const [saved] = useCloudState('favorites', []);
  const [checkins, setCheckins] = useCloudState('checkins', []);
  const active = resolveSection(hash);

  useEffect(() => {
    const previous = document.title;
    document.title = `${active.label} · 谱芽岛`;
    return () => { document.title = previous; };
  }, [active.label]);

  const home = () => { window.location.hash = ''; };
  const search = text => { window.location.hash = 'scores?q=' + encodeURIComponent((text || '').trim()); };
  const openFromHeader = value => { sessionStorage.setItem('classroom.pendingHomeAction', JSON.stringify({ action: 'open', value })); home(); };
  const community = category => { sessionStorage.setItem('classroom.pendingHomeAction', JSON.stringify({ action: 'community', value: category })); home(); };

  const switchSection = nextHash => {
    if (window.location.hash !== '#' + nextHash) {
      window.location.hash = nextHash;
    }
    window.scrollTo({ top: 0, behavior: 'smooth' });
  };

  const scrollToBlock = blockId => {
    document.getElementById(blockId)?.scrollIntoView({ behavior: 'smooth', block: 'start' });
  };

  return <>
    <PageHeader>
      <ClassroomHeader
        assets={assets}
        isSearchPage
        savedCount={saved.length}
        onHome={home}
        onResults={search}
        onCommunity={community}
        onOpen={openFromHeader}
        checkedIn={checkins.includes(localDay())}
        onCheckIn={() => setCheckins(items => [...new Set([...items, localDay()])].slice(-1000))}
      />
    </PageHeader>

    <main className="legal-page">
      <div className="legal-shell">
        <header className="glass-panel legal-hero">
          <div className="legal-hero-top">
            <button type="button" className="outline-button legal-back" onClick={home}>
              <ArrowLeft size={15} weight="bold"/>{tr('返回首页')}
            </button>
            <span className="legal-updated"><BookOpen size={14} weight="duotone" aria-hidden="true"/>版本 {active.version} · 生效日期：{active.updated}</span>
          </div>
          <div className="legal-hero-body">
            <h1>谱芽岛法律条款与政策中心</h1>
            <p>完整载明谱芽岛（puyadao.top）的用户服务协议、个人隐私保护政策、AI 识谱与知识产权声明及社区互动规范。</p>
          </div>
          <div className="legal-notice" role="note">
            <Info size={18} weight="duotone" aria-hidden="true"/>
            <span>重要提示：请在使用谱芽岛网站、AI 识谱工作台及社区服务前仔细阅读以下条款。继续访问、注册或使用本平台，即视为您已充分理解并同意接受对应条款与政策的约束。</span>
          </div>
        </header>

        <div className="legal-layout">
          <aside className="legal-sidebar" aria-label="条款目录">
            <div className="glass-panel legal-nav" role="navigation" aria-label="规则与政策目录">
              <div className="legal-nav-title">
                <LockKey size={16} weight="duotone" aria-hidden="true"/>
                <span>规则与政策目录</span>
              </div>
              <div className="legal-nav-list" role="tablist" aria-label="条款分类">
                {SECTIONS.map(({ id, hash: itemHash, Icon, label, shortDesc }) => {
                  const isActive = active.id === id;
                  return (
                    <button
                      key={id}
                      type="button"
                      role="tab"
                      aria-selected={isActive}
                      className={`legal-nav-item${isActive ? ' is-active' : ''}`}
                      onClick={() => switchSection(itemHash)}
                    >
                      <span className="legal-nav-icon" aria-hidden="true"><Icon size={18} weight="duotone"/></span>
                      <span className="legal-nav-text">
                        <strong>{label}</strong>
                        <small>{shortDesc}</small>
                      </span>
                      <CaretRight className="legal-nav-caret" size={14} aria-hidden="true"/>
                    </button>
                  );
                })}
              </div>
            </div>
          </aside>

          <article className="glass-panel legal-article" role="tabpanel" aria-labelledby="legal-section-heading">
            <div className="legal-article-head">
              <span className="legal-article-icon" aria-hidden="true"><active.Icon size={24} weight="duotone"/></span>
              <div>
                <h2 id="legal-section-heading">{active.label}</h2>
                <p>{active.shortDesc} · 共 {active.blocks.length} 条</p>
              </div>
            </div>

            <div className="legal-toc" aria-label="本页条文速览">
              {active.blocks.map(block => (
                <button key={block.id} type="button" className="legal-toc-chip" onClick={() => scrollToBlock(block.id)}>
                  {block.title}
                </button>
              ))}
            </div>

            <div className="legal-blocks">
              {active.blocks.map(block => (
                <section className="legal-block" id={block.id} key={block.id}>
                  <h3>{block.title}</h3>
                  {block.paragraphs?.map(text => <p key={text}>{text}</p>)}
                  {block.list && (
                    <ul>
                      {block.list.map(item => <li key={item}>{item}</li>)}
                    </ul>
                  )}
                </section>
              ))}
            </div>

            <footer className="legal-article-foot">
              <span>对《{active.label}》有任何疑问，可联系 support@puyadao.top</span>
              <div className="legal-article-actions">
                <button type="button" className="outline-button" onClick={() => window.scrollTo({ top: 0, behavior: 'smooth' })}>
                  <ArrowUp size={14}/>回到顶部
                </button>
                <button type="button" className="coral-button" onClick={home}>
                  返回谱芽岛首页
                </button>
              </div>
            </footer>
          </article>
        </div>
      </div>
    </main>

    <ClassroomFooter onOpen={openFromHeader} onScores={() => search('')} onCommunity={community}/>
  </>;
}
