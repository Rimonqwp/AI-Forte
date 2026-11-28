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
    label: '用户服务条款',
    shortDesc: '平台定位、账号使用、行为准则与服务边界',
    updated: '2026 年 11 月',
    blocks: [
      {
        title: '1. 服务范围与原型演示说明',
        paragraphs: [
          '欢迎使用「谱芽岛」。谱芽岛是一款面向音乐学习者与演奏爱好者的在线音乐学习与 AI 识谱平台，提供曲谱浏览、跟弹练习、AI 音频转吉他谱、转谱工作台试听精修以及社区交流等功能。',
          '当前站点处于原型体验与持续开发阶段，部分示例乐谱、演示编配、社区互动数据与展示统计仅用于功能演示。本页条款为当前版本的用户使用约定，正式运营版本的服务条款将以网站后续公布的文本为准。',
        ],
      },
      {
        title: '2. 账号注册、登录与安全',
        paragraphs: [
          '你可以在未登录状态下浏览公开乐谱；使用云端收藏同步、发布作品、参与讨论或保存个人转谱记录时，需要通过 Google 账号或已验证的邮箱与密码登录。',
          '勾选「记住我」会在当前浏览器持久保留登录状态；取消勾选则仅在当前浏览器会话内有效。请妥善保管账号凭据，因个人设备共享或凭据泄露造成的操作风险由账号持有人自行承担。',
        ],
      },
      {
        title: '3. 合理使用准则',
        list: [
          '不得使用自动化脚本、爬虫或高频并发请求干扰站点正常运行，或绕过任何访问控制与资源配额限制。',
          '不得上传包含恶意代码、病毒、违法违规信息或侵犯他人合法权益的文件与链接。',
          '不得冒充他人身份、伪造作品署名，或利用社区功能发布垃圾广告与骚扰内容。',
        ],
      },
      {
        title: '4. 服务变更与免责说明',
        paragraphs: [
          '我们会持续迭代谱面渲染、AI 转谱模型与社区功能，并可能在必要时对部分实验性功能进行调整、维护或下线。因网络波动、第三方认证服务中断或不可抗力导致的暂时不可用，我们将尽力恢复但不对间接损失承担赔偿责任。',
        ],
      },
    ],
  },
  {
    id: 'privacy',
    hash: 'privacy',
    Icon: ShieldCheck,
    label: '隐私与数据说明',
    shortDesc: '账号数据、本地存储隔离与音频文件处理方式',
    updated: '2026 年 11 月',
    blocks: [
      {
        title: '1. 我们收集哪些信息',
        list: [
          '账号基础信息：当你通过第三方账号或邮箱登录时，我们会读取用于展示与身份识别的昵称、头像、邮箱地址及登录方式记录。',
          '学习与收藏状态：你收藏的乐谱、打卡日期、已完成的练习步骤以及在工作台保存的个人编配版本。',
          '主动上传的内容：你在 AI 识谱或社区中主动提交的音频文件、视频链接、帖子与评论。',
        ],
      },
      {
        title: '2. 浏览器本地存储与账号隔离',
        paragraphs: [
          '为了让你在不同账号之间切换时互不干扰，搜索历史、最近浏览记录、自定义收藏夹、上传的本地头像、登录历史与界面显示偏好（深浅色主题、字号、减弱动效）均按账号 UID 隔离保存在当前浏览器本地。',
          '清理浏览器缓存、切换设备或使用无痕模式可能导致上述仅保存在本地的数据丢失，建议定期关注重要编配的云端保存状态。',
        ],
      },
      {
        title: '3. AI 识谱音频的处理',
        paragraphs: [
          '你上传至 AI 识谱的音频文件仅用于音频解码、声部分离、旋律与和弦转录以及在你的转谱工作台中进行对照试听。我们不会将你未公开的私人音频用于面向其他用户的公开展示，除非你主动选择将整理好的乐谱发布到公共曲库。',
        ],
      },
      {
        title: '4. 你的数据控制权',
        paragraphs: [
          '你可以随时在「账号设定」中修改显示昵称、管理绑定的邮箱/手机号与登录密码、清除搜索历史或浏览记录，或随时退出当前账号。',
        ],
      },
    ],
  },
  {
    id: 'copyright',
    hash: 'copyright',
    Icon: Scales,
    label: 'AI 识谱与版权声明',
    shortDesc: '上传音频授权、AI 谱面准确度与版权申诉处理',
    updated: '2026 年 11 月',
    blocks: [
      {
        title: '1. 上传内容的权利保证',
        paragraphs: [
          '在使用 AI 识谱功能上传音频文件或粘贴外部链接前，你应确保自己对该音频享有合法使用权，或仅将其用于个人学习、研究与练习等合法合理使用场景。因未经授权公开传播受版权保护的录音或词曲作品引发的纠纷，由上传者自行承担责任。',
        ],
      },
      {
        title: '2. AI 生成乐谱的参考性质',
        paragraphs: [
          'AI 识谱生成的吉他六线谱、和弦走向与指弹技巧标记由深度学习模型自动推理与规则编配产生，受原曲混音复杂度、人声叠音与乐器音色影响，可能出现个别错音、节奏偏差或把位不够理想的情况。',
          '生成的乐谱仅供个人学习与扒谱辅助参考，建议在转谱工作台中结合原曲对照试听并手动微调后再练习或分享。',
        ],
      },
      {
        title: '3. 加密音频格式说明',
        paragraphs: [
          '站点仅对部分公开可解析的离线音频格式提供本地/云端转码支持；受 DRM 版权保护或绑定特定设备密钥的加密文件，需由用户在合法合规前提下自行准备通用音频格式（如 MP3、FLAC、WAV）后再行使用。',
        ],
      },
      {
        title: '4. 版权异议与下架处理',
        paragraphs: [
          '谱芽岛尊重词曲作者、表演者与编配者的知识产权。如果你认为站点内任何用户发布的乐谱、封面或讨论内容侵犯了你的合法权益，请保留权属证明并与站点维护方联系，我们将在核实后及时处理或下架相关内容。',
        ],
      },
    ],
  },
  {
    id: 'community-rules',
    hash: 'community-rules',
    Icon: UsersThree,
    label: '社区互动规范',
    shortDesc: '友善交流、尊重署名与共建温暖的音乐社区',
    updated: '2026 年 11 月',
    blocks: [
      {
        title: '1. 鼓励的内容',
        list: [
          '真诚分享你的练琴记录、翻弹视频、识谱心得与指法技巧。',
          '对新手提问给予耐心、建设性的建议，帮助彼此跨过节奏、按弦和换和弦的难关。',
          '发布改编或翻弹谱面时，如实标注原唱、词曲作者与编配署名。',
        ],
      },
      {
        title: '2. 禁止的内容与行为',
        list: [
          '人身攻击、恶意贬低初学者或挑起无关争吵的言论。',
          '未经允许的商业推广、外链引流、刷屏灌水或重复发布无意义内容。',
          '搬运他人原创编配却隐去原作者署名，或冒充官方认证编配。',
        ],
      },
      {
        title: '3. 维护社区氛围',
        paragraphs: [
          '谱芽岛希望成为每个音乐爱好者都能安心练琴、自在分享的小岛。对于违反社区规范的内容，平台有权在不提前通知的情况下进行隐藏、移除或限制相关功能使用。',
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
            <span className="legal-updated"><BookOpen size={14} weight="duotone" aria-hidden="true"/>更新于 {active.updated}</span>
          </div>
          <div className="legal-hero-body">
            <h1>用户条款与隐私说明</h1>
            <p>清晰透明地说明谱芽岛的服务规则、账号与本地数据保护、AI 识谱版权边界以及社区互动规范。</p>
          </div>
          <div className="legal-notice" role="note">
            <Info size={18} weight="duotone" aria-hidden="true"/>
            <span>说明：谱芽岛目前处于音乐学习与 AI 识谱原型演示阶段，以下条款为当前版本的透明使用指引；正式运营条款以后续公布版本为准。</span>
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
                <p>{active.shortDesc}</p>
              </div>
            </div>

            <div className="legal-blocks">
              {active.blocks.map(block => (
                <section className="legal-block" key={block.title}>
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
              <span>已阅读完「{active.label}」？</span>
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
