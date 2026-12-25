/**
     * ============================================================================
     * 2. WORLD CHAPTERS, NPCS, MONSTERS, SEALED CHESTS, VEINS, TITLES & 26 GEAR
     * ============================================================================
     */
    const biomesData = {
      ch1: {
        id: 'ch1', title: '🌑 第一章 · 黑曜和諧荒野', subtitle: 'C大調白鍵 · 和弦共鳴',
        fogColor: 0x091018, groundColor: 0x111d1c, accentColor: 0xd9a74a,
        desc: '黑曜石玄武岩與星辰火炬照亮嘅暮色荒野。探索角落可發現「封印音律寶箱」與可劈開嘅「共鳴水晶礦脈」。'
      },
      ch2: {
        id: 'ch2', title: '⚡ 第二章 · 雷鳴銅管峽谷', subtitle: '12音半音階（含升記號 # 黑鍵）',
        fogColor: 0x180f08, groundColor: 0x24160e, accentColor: 0xf59e0b,
        desc: '狂雷與黃銅鑄造嘅峽谷！附近游蕩著半音階銅管魔像與失真雷狼，並散落著雷鳴寶箱。'
      },
      ch3: {
        id: 'ch3', title: '❄️ 第三章 · 永凍星辰聖殿', subtitle: '音程辨識（大三度 / 純五度）',
        fogColor: 0x071022, groundColor: 0x0e1a30, accentColor: 0x38bdf8,
        desc: '極光籠罩嘅星界冰晶神殿，終極 Boss「寂靜大天使」盤踞於北方祭壇。'
      }
    };

    const biomeNPCsMap = {
      ch1: [
        {
          id: 'npc_orpheus', type: 'mentor', name: '大魔導師 · 奧菲斯', role: 'Arcane Music Archmage', avatar: '🧙‍♂️',
          x: -3.5, z: 2.5, robeColor: 0x1e1b4b, hatColor: 0x312e81, orbColor: 0x38bdf8,
          dialogue: '「歡迎來到黑曜荒野！按 [空白鍵 / J] 揮出『奧術音刃』可斬擊魔物或劈開野生水晶礦脈；戰鬥失誤時抓準金色光環按 [空白鍵] 更可觸發『完美節拍格擋』！」',
          actionLabel: '🎵 接受魔導音律試煉 (+MP & 經驗)', actionType: 'trial'
        },
        {
          id: 'npc_bach', type: 'forge', name: '矮人鍛造師 · 巴赫', role: 'Master Rune Blacksmith', avatar: '⚒️',
          x: -7.5, z: -2.0, robeColor: 0x78350f, propType: 'anvil', orbColor: 0xf59e0b,
          dialogue: '「戰鬥磨損會降低指揮杖與法袍威力！把採集到的音律礦石與共鳴古木交給我，我替你修復並重鑄四槽神兵！」',
          actionLabel: '⚒️ 開啟黑鐵共鳴鍛造爐', actionType: 'forge'
        },
        {
          id: 'npc_mimi', type: 'gather', name: '採集精靈 · 咪咪', role: 'Crystal Vein Sprite', avatar: '🧚‍♀️',
          x: 6.5, z: 2.0, robeColor: 0x0f766e, propType: 'crystal', orbColor: 0x2dd4bf,
          dialogue: '「水晶礦脈升級至 3.0 啦！支援隨機古典名曲曲庫、AI 即時作曲、長按滑條與真實樂器麥克風收音！」',
          actionLabel: '⛏️ 進入節奏採集 3.0 / 調音器', actionType: 'gather'
        },
        {
          id: 'npc_siren', type: 'familiar', name: '樂靈馴養師 · 賽蓮', role: 'Astral Familiar Keeper', avatar: '🦉',
          x: 4.5, z: -4.5, robeColor: 0x4c1d95, orbColor: 0xc084fc,
          dialogue: '「餵食採集素材可以讓星界樂靈升星覺醒（1★ → 3★）！覺醒後在節奏採集 3.0 中會定期自動幫你接住漏掉的音符！」',
          actionLabel: '🦉 管理與升星隨行樂靈', actionType: 'familiars'
        },
        {
          id: 'tablet_ch1', type: 'sightread', name: '📜 古代五線譜石碑', role: 'Treble Clef Monolith', avatar: '📜',
          x: 0, z: 11.5, propType: 'monolith', orbColor: 0x38bdf8,
          dialogue: '「石碑上刻劃著古老的高音譜號五線譜。辨識音符高度並以魔導指揮杖奏響，即可獲得魔力洗禮！」',
          actionLabel: '📜 進行高音譜號識譜試煉', actionType: 'sightread'
        }
      ],
      ch2: [
        {
          id: 'npc_wagner', type: 'forge', name: '雷鳴鐵匠 · 華格納', role: 'Thunder Brass Forgemaster', avatar: '⚡',
          x: -6.5, z: 2.5, robeColor: 0x92400e, propType: 'anvil', orbColor: 0xfacc15,
          dialogue: '「雷鳴峽谷的魔獸披著半音階重甲！快用你採集到的『雷霆共振石』鍛造《雷霆共振電結他杖》吧！」',
          actionLabel: '⚒️ 開啟雷鳴鍛造爐', actionType: 'forge'
        },
        {
          id: 'npc_paganini', type: 'mentor', name: '峽谷流浪樂師 · 帕格尼尼', role: 'Chromatic Virtuoso', avatar: '🎻',
          x: 6.0, z: 2.5, robeColor: 0x7f1d1d, orbColor: 0xf43f5e,
          dialogue: '「掌握 C#、F#、G# 等升記號黑鍵，才能演奏出疾風驟雨般的狂想曲！」',
          actionLabel: '🎹 挑戰 12 音半音階試煉', actionType: 'trial_chromatic'
        },
        {
          id: 'npc_mimi_2', type: 'gather', name: '雷晶採集者 · 咪咪', role: 'Thunder Vein Sprite', avatar: '🧚‍♀️',
          x: 0, z: 9.5, robeColor: 0x0f766e, propType: 'crystal', orbColor: 0x2dd4bf,
          dialogue: '「峽谷礦脈蘊含高能雷霆共振石，快來演奏滑條音符觸發 FEVER 採集吧！」',
          actionLabel: '⛏️ 採集雷鳴礦脈 3.0', actionType: 'gather'
        }
      ],
      ch3: [
        {
          id: 'npc_debussy', type: 'mentor', name: '星界占星師 · 德布西', role: 'Celestial Interval Sage', avatar: '🌌',
          x: -5.5, z: 3.0, robeColor: 0x1e3a8a, orbColor: 0x38bdf8,
          dialogue: '「大三度、純四度與純五度構成了宇宙星辰軌道。準備好迎接二階段狂暴的寂靜大天使了嗎？」',
          actionLabel: '❄️ 進行星界音程試煉', actionType: 'trial_intervals'
        },
        {
          id: 'npc_warden', type: 'forge', name: '星殿鑄造官 · 奧古斯都', role: 'Astral Armory Keeper', avatar: '🛡️',
          x: 5.5, z: 3.0, robeColor: 0x312e81, propType: 'anvil', orbColor: 0x818cf8,
          dialogue: '「以魔王結晶與星辰琴弦鑄造終極聖兵《星界交響大魔導杖》，粉碎寂靜大天使的領域！」',
          actionLabel: '⚒️ 鍛造終極星界神兵', actionType: 'forge'
        }
      ]
    };

    // Sealed Musical Treasure Chests & Slashable Crystal Veins across the 3 Biomes
    const biomeChestsMap = {
      ch1: [
        { id: 'chest_ch1_1', name: '封印音律寶箱·荒野遺寶', x: -13.5, z: -10.5, theory: 'white', noteCount: 3, rewardGearPool: ['ivory_chant_sword', 'silver_lyre_offhand', 'silver_resonance_mail'], rewardCore: 0, opened: false },
        { id: 'chest_ch1_2', name: '封印音律寶箱·星辰秘匣', x: 14.0, z: -11.5, theory: 'white', noteCount: 3, rewardGearPool: ['mithril_harp_rapier', 'golden_tuning_fork', 'astral_staff_crest'], rewardCore: 1, opened: false }
      ],
      ch2: [
        { id: 'chest_ch2_1', name: '封印音律寶箱·雷鳴銅匣', x: -13.5, z: -10.5, theory: 'chromatic', noteCount: 3, rewardGearPool: ['thunder_stratocaster', 'thunder_amplifier_orb', 'thunderplate_cuirass'], rewardCore: 1, opened: false },
        { id: 'chest_ch2_2', name: '封印音律寶箱·深淵黑匣', x: 14.0, z: -11.5, theory: 'chromatic', noteCount: 3, rewardGearPool: ['abyssal_bass_scythe', 'dragon_horn_resonator', 'crimson_distortion_pick'], rewardCore: 1, opened: false }
      ],
      ch3: [
        { id: 'chest_ch3_1', name: '封印音律寶箱·永凍聖匣', x: -13.5, z: -10.5, theory: 'intervals', noteCount: 2, rewardGearPool: ['glacial_organ_scepter', 'frost_chime_censer', 'glacial_choir_vestments'], rewardCore: 1, opened: false },
        { id: 'chest_ch3_2', name: '封印音律寶箱·星界神匣', x: 14.0, z: -11.5, theory: 'intervals', noteCount: 2, rewardGearPool: ['astral_symphony_greatsword', 'celestial_grimoire', 'dragonscale_symphony_armor', 'silence_breaker_sigil'], rewardCore: 2, opened: false }
      ]
    };

    const biomeVeinsMap = {
      ch1: [
        { id: 'vein_1_1', name: '共鳴水晶礦脈', x: 11.5, z: -3.5, hp: 2, maxHp: 2, respawnTimer: 0 },
        { id: 'vein_1_2', name: '共鳴水晶礦脈', x: -11.5, z: -5.5, hp: 2, maxHp: 2, respawnTimer: 0 },
        { id: 'vein_1_3', name: '星輝古木礦簇', x: 7.5, z: 10.5, hp: 2, maxHp: 2, respawnTimer: 0 }
      ],
      ch2: [
        { id: 'vein_2_1', name: '雷霆共振礦脈', x: 11.5, z: -3.5, hp: 2, maxHp: 2, respawnTimer: 0 },
        { id: 'vein_2_2', name: '雷霆共振礦脈', x: -11.5, z: -5.5, hp: 2, maxHp: 2, respawnTimer: 0 },
        { id: 'vein_2_3', name: '黃銅共鳴礦簇', x: 7.5, z: 10.5, hp: 2, maxHp: 2, respawnTimer: 0 }
      ],
      ch3: [
        { id: 'vein_3_1', name: '永凍星晶礦脈', x: 11.5, z: -3.5, hp: 2, maxHp: 2, respawnTimer: 0 },
        { id: 'vein_3_2', name: '永凍星晶礦脈', x: -11.5, z: -5.5, hp: 2, maxHp: 2, respawnTimer: 0 },
        { id: 'vein_3_3', name: '極光琴弦礦簇', x: 7.5, z: 10.5, hp: 2, maxHp: 2, respawnTimer: 0 }
      ]
    };

    const biomeMonstersMap = {
      ch1: [
        { id: 'm1_slime', isBoss: false, lv: 1, name: '走音史萊姆', avatar: '🟢', affinity: 'major', theory: 'white', homeX: 4.5, homeZ: -2.5, x: 4.5, z: -2.5, patrolAngle: 0, patrolRadius: 2.2, hp: 85, maxHp: 85, atk: 15, shield: 0, stunned: 0, enraged: false, enrageCountdown: 0, instrument: 'piano', noteCount: 1, durabilityCost: 7, rewardMana: 30, rewardExp: 45, rewardMats: { ore: 2, wood: 1, string: 0, thunder: 0, core: 0 }, respawnTimer: 0 },
        { id: 'm1_bat', isBoss: false, lv: 2, name: '噪音夜蝠', avatar: '🦇', affinity: 'minor', theory: 'white', homeX: -3.5, homeZ: -6.5, x: -3.5, z: -6.5, patrolAngle: 1.5, patrolRadius: 2.8, hp: 100, maxHp: 100, atk: 18, shield: 0, stunned: 0, enraged: false, enrageCountdown: 0, instrument: 'guitar', noteCount: 2, durabilityCost: 8, rewardMana: 35, rewardExp: 55, rewardMats: { ore: 1, wood: 2, string: 1, thunder: 0, core: 0 }, respawnTimer: 0 },
        { id: 'm1_gargoyle', isBoss: false, lv: 3, name: '荒野石像鬼', avatar: '🗿', affinity: 'major', theory: 'white', homeX: 8.5, homeZ: -7.5, x: 8.5, z: -7.5, patrolAngle: 3.1, patrolRadius: 2.0, hp: 120, maxHp: 120, atk: 22, shield: 1, stunned: 0, enraged: false, enrageCountdown: 0, instrument: 'piano', noteCount: 2, durabilityCost: 10, rewardMana: 45, rewardExp: 70, rewardMats: { ore: 3, wood: 2, string: 1, thunder: 0, core: 0 }, respawnTimer: 0 },
        { id: 'boss_malakor', isBoss: true, lv: 5, name: '混沌指揮家·馬拉科爾', avatar: '👑', affinity: 'minor', theory: 'white', homeX: 0, homeZ: -15.5, x: 0, z: -15.5, patrolAngle: 0, patrolRadius: 1.2, hp: 340, maxHp: 340, atk: 35, shield: 2, stunned: 0, enraged: false, enrageCountdown: 0, instrument: 'organ', noteCount: 3, durabilityCost: 14, rewardMana: 110, rewardExp: 240, rewardMats: { ore: 5, wood: 4, string: 3, thunder: 1, core: 1 }, respawnTimer: 0 }
      ],
      ch2: [
        { id: 'm2_golem', isBoss: false, lv: 5, name: '半音階銅管魔像', avatar: '🤖', affinity: 'major', theory: 'chromatic', homeX: 5.5, homeZ: -4.0, x: 5.5, z: -4.0, patrolAngle: 0.4, patrolRadius: 2.5, hp: 165, maxHp: 165, atk: 26, shield: 1, stunned: 0, enraged: false, enrageCountdown: 0, instrument: 'guitar', noteCount: 2, durabilityCost: 10, rewardMana: 50, rewardExp: 95, rewardMats: { ore: 3, wood: 2, string: 1, thunder: 2, core: 0 }, respawnTimer: 0 },
        { id: 'm2_wolf', isBoss: false, lv: 6, name: '失真雷狼', avatar: '🐺', affinity: 'minor', theory: 'chromatic', homeX: -6.0, homeZ: -5.5, x: -6.0, z: -5.5, patrolAngle: 2.2, patrolRadius: 3.2, hp: 185, maxHp: 185, atk: 31, shield: 1, stunned: 0, enraged: false, enrageCountdown: 0, instrument: 'guitar', noteCount: 2, durabilityCost: 12, rewardMana: 60, rewardExp: 120, rewardMats: { ore: 3, wood: 3, string: 2, thunder: 3, core: 0 }, respawnTimer: 0 },
        { id: 'boss_rhapsody', isBoss: true, lv: 8, name: '雷鳴狂想領主', avatar: '⚡', affinity: 'minor', theory: 'chromatic', homeX: 0, homeZ: -16.0, x: 0, z: -16.0, patrolAngle: 0, patrolRadius: 1.5, hp: 430, maxHp: 430, atk: 40, shield: 2, stunned: 0, enraged: false, enrageCountdown: 0, instrument: 'guitar', noteCount: 3, durabilityCost: 15, rewardMana: 130, rewardExp: 300, rewardMats: { ore: 5, wood: 4, string: 3, thunder: 4, core: 1 }, respawnTimer: 0 }
      ],
      ch3: [
        { id: 'm3_siren', isBoss: false, lv: 8, name: '寒冰音程塞壬', avatar: '❄️', affinity: 'major', theory: 'intervals', homeX: 5.5, homeZ: -4.5, x: 5.5, z: -4.5, patrolAngle: 0.8, patrolRadius: 2.6, hp: 215, maxHp: 215, atk: 34, shield: 1, stunned: 0, enraged: false, enrageCountdown: 0, instrument: 'piano', noteCount: 2, durabilityCost: 12, rewardMana: 70, rewardExp: 150, rewardMats: { ore: 4, wood: 3, string: 3, thunder: 2, core: 0 }, respawnTimer: 0 },
        { id: 'm3_beast', isBoss: false, lv: 9, name: '虛空管風琴獸', avatar: '👁️', affinity: 'minor', theory: 'intervals', homeX: -5.5, homeZ: -5.5, x: -5.5, z: -5.5, patrolAngle: 2.6, patrolRadius: 2.4, hp: 245, maxHp: 245, atk: 38, shield: 2, stunned: 0, enraged: false, enrageCountdown: 0, instrument: 'organ', noteCount: 2, durabilityCost: 13, rewardMana: 80, rewardExp: 175, rewardMats: { ore: 4, wood: 4, string: 3, thunder: 3, core: 0 }, respawnTimer: 0 },
        { id: 'boss_seraphiel', isBoss: true, lv: 12, name: '寂靜大天使·塞拉菲爾', avatar: '👼', affinity: 'major', theory: 'intervals', homeX: 0, homeZ: -16.5, x: 0, z: -16.5, patrolAngle: 0, patrolRadius: 1.2, hp: 540, maxHp: 540, atk: 48, shield: 3, stunned: 0, enraged: false, enrageCountdown: 0, instrument: 'organ', noteCount: 2, durabilityCost: 16, rewardMana: 160, rewardExp: 420, rewardMats: { ore: 7, wood: 6, string: 5, thunder: 5, core: 2 }, respawnTimer: 0 }
      ]
    };

    const babelMasterpieces = [
      { floor: 1, title: '第一層：貝多芬《歡樂頌》(Ode to Joy)', composer: 'Ludwig van Beethoven', notes: ['Mi', 'Mi', 'Fa', 'Sol', 'Sol', 'Fa', 'Mi', 'Re'], instrument: 'piano', rewardSP: 1, rewardMats: { ore: 3, wood: 2, string: 2, thunder: 0, core: 0 }, desc: '古典樂最輝煌嘅大調聖詠旋律，以純淨白鍵級進構成。' },
      { floor: 2, title: '第二層：貝多芬《第五號交響曲·命運》', composer: 'Ludwig van Beethoven', notes: ['Sol', 'Sol', 'Sol', 'Re#'], instrument: 'organ', rewardSP: 1, rewardMats: { ore: 4, wood: 3, string: 2, thunder: 2, core: 0 }, desc: '「命運在敲門！」包含大三度下行至升記號黑鍵（D#/Eb）嘅震撼動機。' },
      { floor: 3, title: '第三層：莫扎特《土耳其進行曲》動機', composer: 'Wolfgang Amadeus Mozart', notes: ['Si', 'La', 'Sol#', 'La', "Do'"], instrument: 'piano', rewardSP: 1, rewardMats: { ore: 5, wood: 4, string: 3, thunder: 2, core: 0 }, desc: '靈巧華麗嘅半音階裝飾迴旋，考驗對 G# 與高音 Do 的精準掌握。' },
      { floor: 4, title: '第四層：巴哈《G弦上的詠嘆調》', composer: 'Johann Sebastian Bach', notes: ['Mi', 'Fa#', 'Sol', 'La', 'Si', 'Sol'], instrument: 'guitar', rewardSP: 2, rewardMats: { ore: 6, wood: 5, string: 4, thunder: 3, core: 1 }, desc: '巴洛克復調音樂之巔，蘊含升 F（F#）的莊嚴旋律線條，通關可獲魔王結晶！' }
    ];

    const abyssTitlesData = [
      { id: 'novice_bard', name: '音律見習生', reqFloor: 0, bonusText: '初始稱號（無額外加成）', atk: 0, def: 0, mp: 0 },
      { id: 'chord_seeker', name: '和聲探索者', reqFloor: 2, bonusText: '魔導攻擊 +8，魔力上限 +15 MP', atk: 8, def: 0, mp: 15 },
      { id: 'thunder_soloist', name: '狂雷獨奏者', reqFloor: 5, bonusText: '魔導攻擊 +18，奧術護甲 +8', atk: 18, def: 8, mp: 20 },
      { id: 'symphony_knight', name: '交響聖殿騎士', reqFloor: 8, bonusText: '魔導攻擊 +28，奧術護甲 +16，魔力 +35 MP', atk: 28, def: 16, mp: 35 },
      { id: 'absolute_archmage', name: '絕對音感大魔導', reqFloor: 12, bonusText: '全屬性巔峰：魔攻 +45，護甲 +25，魔力 +60 MP', atk: 45, def: 25, mp: 60 }
    ];

    const skillTreesData = [
      {
        branch: 'pianist', title: '🎹 聖詠鋼琴魔導派', color: 'text-cyan-300 border-cyan-500/70',
        nodes: [
          { id: 'p_harmonic_strike', name: '雙音和聲重擊', maxLv: 3, desc: '普攻與答題攻擊額外造成 +15% 魔導傷害，答題多削弱 1 層 Boss 護盾。' },
          { id: 'p_pitch_meditation', name: '絕對音感冥想', maxLv: 3, desc: '連續答對時，每次額外恢復 +8 MP。' }
        ]
      },
      {
        branch: 'guitarist', title: '🎸 狂雷結他戰法派', color: 'text-amber-300 border-amber-500/70',
        nodes: [
          { id: 'g_overdrive', name: '失真超載暴擊', maxLv: 3, desc: '法杖耐久低於 40% 或裝備結他系兵器時，所有傷害額外 +22%。' },
          { id: 'g_riff_lifesteal', name: '嗜血連段 (Riff)', maxLv: 3, desc: '每次成功答題攻擊自動吸取 12 點生命值 (HP)。' }
        ]
      },
      {
        branch: 'conductor', title: '🎼 皇家交響指揮派', color: 'text-purple-300 border-purple-500/70',
        nodes: [
          { id: 'c_dual_familiar', name: '雙重樂靈契約', maxLv: 1, desc: '核心奧義：允許同時召喚 2 隻星界樂靈隨行並疊加被動效果！' },
          { id: 'c_symphonic_shield', name: '交響聖詠護盾', maxLv: 3, desc: '施放任何奧義時，額外為自身附加 35 點魔導護盾吸收傷害。' }
        ]
      }
    ];

    const gearSetsData = {
      astral: {
        name: '星詠交響套裝',
        color: 'text-amber-300',
        bonus2: '【2件】魔導攻擊 +18，魔力上限 +35 MP',
        bonus4: '【4件】全奧義傷害 +25%，每次答題額外回復 +8 MP'
      },
      thunder: {
        name: '狂雷失真套裝',
        color: 'text-yellow-300',
        bonus2: '【2件】魔導攻擊 +15，小調共鳴傷害 +18%',
        bonus4: '【4件】普攻與答題附帶雷霆連鎖（+28% 總傷害）'
      },
      glacial: {
        name: '永凍聖詠套裝',
        color: 'text-cyan-300',
        bonus2: '【2件】奧術護甲 +14，生命上限 +55 HP',
        bonus4: '【4件】戰鬥開場自動獲得 50 點聖詠護盾，大調共鳴 +25%'
      }
    };

    const defaultGearCatalog = [
      { id: 'rusty_blade', rarity: 'N', setId: null, name: '見習高音譜號魔杖', slot: 'weapon', category: 'piano', affinity: 'neutral', icon: '🪄', baseAtk: 14, baseDef: 0, mpBonus: 10, durability: 60, maxDurability: 60, level: 0, owned: true, desc: '鑲嵌微型共鳴水晶嘅見習魔導指揮杖。', craftCost: null },
      { id: 'ivory_chant_sword', rarity: 'R', setId: 'astral', name: '象牙聖詠指揮杖', slot: 'weapon', category: 'piano', affinity: 'major', icon: '🎼', baseAtk: 26, baseDef: 2, mpBonus: 20, durability: 80, maxDurability: 80, level: 0, owned: false, desc: '【星詠套裝】鋼琴系｜大調共鳴：大調傷害 +20%，星隕協奏 +25%。', craftCost: { ore: 3, wood: 2, string: 1, thunder: 0, core: 0 } },
      { id: 'rosewood_folk_axe', rarity: 'R', setId: null, name: '紫檀共鳴琴弦杖斧', slot: 'weapon', category: 'guitar', affinity: 'major', icon: '🎸', baseAtk: 28, baseDef: 0, mpBonus: 18, durability: 85, maxDurability: 85, level: 0, owned: false, desc: '結他系｜大調共鳴：以千年紫檀木與魔導鋼弦鍛造。', craftCost: { ore: 3, wood: 4, string: 1, thunder: 0, core: 0 } },
      { id: 'mithril_harp_rapier', rarity: 'SR', setId: 'astral', name: '秘銀豎琴星輝杖', slot: 'weapon', category: 'piano', affinity: 'minor', icon: '🎐', baseAtk: 36, baseDef: 3, mpBonus: 35, durability: 90, maxDurability: 90, level: 0, owned: false, desc: '【星詠套裝】鋼琴系｜小調共鳴：冷冽小調銀輝，大幅提升 MP 上限。', craftCost: { ore: 5, wood: 3, string: 2, thunder: 0, core: 0 } },
      { id: 'thunder_stratocaster', rarity: 'SR', setId: 'thunder', name: '雷霆共振電結他杖', slot: 'weapon', category: 'guitar', affinity: 'minor', icon: '⚡', baseAtk: 48, baseDef: 2, mpBonus: 35, durability: 105, maxDurability: 105, level: 0, owned: false, desc: '【狂雷套裝】結他系：蘊含雷鳴峽谷之雷霆共振石，狂雷獨奏 +30%。', craftCost: { ore: 6, wood: 4, string: 2, thunder: 3, core: 0 } },
      { id: 'glacial_organ_scepter', rarity: 'SR', setId: 'glacial', name: '永凍管風琴冰晶杖', slot: 'weapon', category: 'piano', affinity: 'major', icon: '❄️', baseAtk: 52, baseDef: 6, mpBonus: 45, durability: 115, maxDurability: 115, level: 0, owned: false, desc: '【永凍套裝】鋼琴系：極地萬年玄冰雕琢，兼具高防禦與神聖和聲。', craftCost: { ore: 6, wood: 5, string: 3, thunder: 2, core: 0 } },
      { id: 'abyssal_bass_scythe', rarity: 'SSR', setId: 'thunder', name: '深淵重金屬低音戰鐮', slot: 'weapon', category: 'guitar', affinity: 'minor', icon: '🔥', baseAtk: 64, baseDef: 4, mpBonus: 50, durability: 125, maxDurability: 125, level: 0, owned: false, desc: '【狂雷套裝】傳說結他系｜超低頻震波撕裂護盾，暴擊傷害毀天滅地。', craftCost: { ore: 8, wood: 5, string: 3, thunder: 4, core: 1 } },
      { id: 'astral_symphony_greatsword', rarity: 'SSR', setId: 'astral', name: '星界交響大魔導杖', slot: 'weapon', category: 'piano', affinity: 'dual', icon: '🌟', baseAtk: 70, baseDef: 6, mpBonus: 65, durability: 135, maxDurability: 135, level: 0, owned: false, desc: '【星詠套裝】終極神兵｜雙調共鳴：所有音樂奧義傷害 +25%。', craftCost: { ore: 9, wood: 6, string: 4, thunder: 4, core: 1 } },

      { id: 'oak_echo_bell', rarity: 'N', setId: null, name: '橡木共鳴手搖鈴', slot: 'offhand', category: 'offhand', affinity: 'neutral', icon: '🔔', baseAtk: 4, baseDef: 3, mpBonus: 10, durability: 80, maxDurability: 80, level: 0, owned: true, desc: '能穩定魔導波長嘅入門副手共鳴器。', craftCost: null },
      { id: 'silver_lyre_offhand', rarity: 'R', setId: 'astral', name: '銀月吟遊小豎琴', slot: 'offhand', category: 'offhand', affinity: 'major', icon: '🪕', baseAtk: 11, baseDef: 6, mpBonus: 25, durability: 95, maxDurability: 95, level: 0, owned: false, desc: '【星詠套裝】副手共鳴器｜大調時額外增幅魔攻與法力上限。', craftCost: { ore: 3, wood: 3, string: 2, thunder: 0, core: 0 } },
      { id: 'thunder_amplifier_orb', rarity: 'SR', setId: 'thunder', name: '雷鳴真空管共鳴晶球', slot: 'offhand', category: 'offhand', affinity: 'minor', icon: '🔮', baseAtk: 19, baseDef: 8, mpBonus: 40, durability: 110, maxDurability: 110, level: 0, owned: false, desc: '【狂雷套裝】副手共鳴器｜放大電結他與暗影和弦波長，大幅提升魔攻。', craftCost: { ore: 5, wood: 3, string: 2, thunder: 3, core: 0 } },
      { id: 'frost_chime_censer', rarity: 'SR', setId: 'glacial', name: '極光冰鈴聖詠香爐', slot: 'offhand', category: 'offhand', affinity: 'major', icon: '🎐', baseAtk: 16, baseDef: 13, mpBonus: 45, durability: 115, maxDurability: 115, level: 0, owned: false, desc: '【永凍套裝】副手共鳴器｜散發冰晶音霧，兼顧奧術護甲與回魔。', craftCost: { ore: 5, wood: 4, string: 3, thunder: 2, core: 0 } },
      { id: 'dragon_horn_resonator', rarity: 'SSR', setId: 'thunder', name: '古龍號角共鳴器', slot: 'offhand', category: 'offhand', affinity: 'dual', icon: '📯', baseAtk: 26, baseDef: 11, mpBonus: 55, durability: 130, maxDurability: 130, level: 0, owned: false, desc: '【狂雷套裝】傳說副手｜吹響遠古龍吟震懾全場魔物。', craftCost: { ore: 7, wood: 5, string: 3, thunder: 4, core: 1 } },
      { id: 'celestial_grimoire', rarity: 'SSR', setId: 'astral', name: '星辰交響禁典', slot: 'offhand', category: 'offhand', affinity: 'dual', icon: '📘', baseAtk: 29, baseDef: 14, mpBonus: 65, durability: 135, maxDurability: 135, level: 0, owned: false, desc: '【星詠套裝】傳說副手魔導書｜記載宇宙創世和聲，全屬性大幅飛躍！', craftCost: { ore: 8, wood: 5, string: 4, thunder: 3, core: 1 } },

      { id: 'bard_linen_cloak', rarity: 'N', setId: null, name: '午夜天鵝絨魔導袍', slot: 'armor', category: 'armor', affinity: 'neutral', icon: '🧥', baseAtk: 2, baseDef: 6, mpBonus: 15, durability: 70, maxDurability: 70, level: 0, owned: true, desc: '繡有金色五線譜暗紋的魔導師法袍。', craftCost: null },
      { id: 'silver_resonance_mail', rarity: 'R', setId: 'astral', name: '銀絲共鳴魔導法衣', slot: 'armor', category: 'armor', affinity: 'major', icon: '🛡️', baseAtk: 6, baseDef: 16, mpBonus: 25, durability: 95, maxDurability: 95, level: 0, owned: false, desc: '【星詠套裝】MaxHP +30，大幅減輕物理與聲波反擊。', craftCost: { ore: 5, wood: 3, string: 2, thunder: 0, core: 0 } },
      { id: 'thunderplate_cuirass', rarity: 'SR', setId: 'thunder', name: '雷銅星紋重法袍', slot: 'armor', category: 'armor', affinity: 'minor', icon: '🦺', baseAtk: 12, baseDef: 24, mpBonus: 35, durability: 115, maxDurability: 115, level: 0, owned: false, desc: '【狂雷套裝】MaxHP +50，抵禦雷鳴峽谷高壓電流。', craftCost: { ore: 6, wood: 4, string: 2, thunder: 3, core: 0 } },
      { id: 'glacial_choir_vestments', rarity: 'SR', setId: 'glacial', name: '永凍聖詠冰晶法衣', slot: 'armor', category: 'armor', affinity: 'major', icon: '🥼', baseAtk: 10, baseDef: 29, mpBonus: 45, durability: 120, maxDurability: 120, level: 0, owned: false, desc: '【永凍套裝】MaxHP +65，極光結界大幅吸收敵方反擊傷害。', craftCost: { ore: 6, wood: 5, string: 3, thunder: 2, core: 0 } },
      { id: 'abyssal_requiem_mantle', rarity: 'SSR', setId: 'glacial', name: '極光安魂曲大聖袍', slot: 'armor', category: 'armor', affinity: 'dual', icon: '🥻', baseAtk: 15, baseDef: 36, mpBonus: 60, durability: 140, maxDurability: 140, level: 0, owned: false, desc: '【永凍套裝】傳說防具｜MaxHP +95，宛如穿戴整片極光星幕。', craftCost: { ore: 8, wood: 6, string: 4, thunder: 3, core: 1 } },
      { id: 'dragonscale_symphony_armor', rarity: 'SSR', setId: 'astral', name: '龍鱗星界大魔導袍', slot: 'armor', category: 'armor', affinity: 'dual', icon: '👘', baseAtk: 18, baseDef: 35, mpBonus: 60, durability: 140, maxDurability: 140, level: 0, owned: false, desc: '【星詠套裝】終極法袍｜MaxHP +85，魔力與防禦達至巔峰。', craftCost: { ore: 9, wood: 6, string: 4, thunder: 4, core: 1 } },

      { id: 'bronze_metronome', rarity: 'N', setId: null, name: '青銅節拍魔導懷錶', slot: 'relic', category: 'relic', affinity: 'neutral', icon: '⏱️', baseAtk: 2, baseDef: 2, mpBonus: 15, durability: 100, maxDurability: 100, level: 0, owned: true, desc: '提升魔導上限 +15 MP。', craftCost: null },
      { id: 'golden_tuning_fork', rarity: 'R', setId: 'astral', name: '古代黃金音叉聖印', slot: 'relic', category: 'relic', affinity: 'major', icon: '🔱', baseAtk: 8, baseDef: 4, mpBonus: 40, durability: 120, maxDurability: 120, level: 0, owned: false, desc: '【星詠套裝】魔力上限 +40 MP，所有奧義傷害 +15%。', craftCost: { ore: 5, wood: 4, string: 2, thunder: 0, core: 0 } },
      { id: 'crimson_distortion_pick', rarity: 'SR', setId: 'thunder', name: '猩紅失真雷電撥片', slot: 'relic', category: 'relic', affinity: 'minor', icon: '🎸', baseAtk: 15, baseDef: 5, mpBonus: 45, durability: 130, maxDurability: 130, level: 0, owned: false, desc: '【狂雷套裝】電結他與普攻連段暴擊率大幅提升！', craftCost: { ore: 6, wood: 4, string: 3, thunder: 3, core: 0 } },
      { id: 'astral_staff_crest', rarity: 'SR', setId: 'astral', name: '星辰五線譜徽章', slot: 'relic', category: 'relic', affinity: 'dual', icon: '🔯', baseAtk: 13, baseDef: 6, mpBonus: 55, durability: 140, maxDurability: 140, level: 0, owned: false, desc: '【星詠套裝】聽音試煉時自動揭示首個提示音符！', craftCost: { ore: 7, wood: 5, string: 4, thunder: 2, core: 0 } },
      { id: 'frost_diapason_crown', rarity: 'SSR', setId: 'glacial', name: '永凍和諧冰冠聖印', slot: 'relic', category: 'relic', affinity: 'dual', icon: '👑', baseAtk: 18, baseDef: 12, mpBonus: 70, durability: 155, maxDurability: 155, level: 0, owned: false, desc: '【永凍套裝】神話聖印｜大幅強化全屬性與聖詠護盾上限。', craftCost: { ore: 8, wood: 5, string: 4, thunder: 3, core: 1 } },
      { id: 'silence_breaker_sigil', rarity: 'SSR', setId: 'thunder', name: '寂靜破除者聖印', slot: 'relic', category: 'relic', affinity: 'dual', icon: '💠', baseAtk: 22, baseDef: 10, mpBonus: 75, durability: 160, maxDurability: 160, level: 0, owned: false, desc: '【狂雷套裝】封印大天使之力嘅聖印，全屬性大幅飛躍！', craftCost: { ore: 8, wood: 6, string: 5, thunder: 4, core: 2 } }
    ];

    let gearCatalog = JSON.parse(JSON.stringify(defaultGearCatalog));

    const defaultFamiliars = [
      { id: 'chrono_sentinel', name: '節拍哨兵·克羅諾', icon: '🕰️', orbColor: 0xfacc15, starLevel: 1, role: '魔力回流 · 自動接音', unlocked: true, unlockCondition: '初始夥伴', desc: '每次答題額外恢復 +6 MP；升星後在採集 3.0 中每 9 秒自動接住漏掉音符！' },
      { id: 'nocturne_owl', name: '銀翼音梟·諾克圖', icon: '🦉', orbColor: 0x38bdf8, starLevel: 1, role: '小調共鳴 · 洞察排除', unlocked: false, unlockCondition: '完成五線譜石碑或巴別塔第 1 層解鎖', desc: '戰鬥自動排除錯誤音符，小調共鳴 +20%；升星後增強自動接音頻率！' },
      { id: 'chord_gryphon', name: '烈焰和弦獅鷲', icon: '🦅', orbColor: 0xf43f5e, starLevel: 1, role: '和聲追擊 · 破甲猛攻', unlocked: false, unlockCondition: '擊敗任意附近魔物解鎖', desc: '成功答題後發動和聲烈焰追擊（45%~75% 魔攻額外傷害）！' }
    ];

    let familiarsList = JSON.parse(JSON.stringify(defaultFamiliars));

    const musicUltimates = [
      { id: 1, key: '1', name: '音波震盪波', icon: '🌊', cost: 35, btnGrad: 'from-cyan-800 to-slate-900 border-cyan-400/80' },
      { id: 2, key: '2', name: '聖詠治癒和弦', icon: '💚', cost: 40, btnGrad: 'from-emerald-800 to-slate-900 border-emerald-400/80' },
      { id: 3, key: '3', name: '鋼琴星隕協奏', icon: '🌠', cost: 60, btnGrad: 'from-indigo-800 to-slate-950 border-indigo-400/80' },
      { id: 4, key: '4', name: '狂雷電結他獨奏', icon: '⚡', cost: 65, btnGrad: 'from-amber-700 to-slate-950 border-amber-400/80' },
      { id: 5, key: '5', name: '終焉交響風暴', icon: '🔥', cost: 95, btnGrad: 'from-rose-800 to-slate-950 border-rose-400/80' },
      { id: 6, key: '6', name: '靈魂協奏曲(自創)', icon: '🎼', cost: 80, btnGrad: 'from-purple-800 via-fuchsia-900 to-slate-950 border-amber-300' }
    ];

    const gameState = {
      currentBiome: 'ch1',
      level: 1, exp: 0, sp: 1,
      hp: 130, maxHp: 130, barrier: 0, mana: 70,
      materials: { ore: 3, wood: 3, string: 1, thunder: 0, core: 0 },
      equipped: { weaponId: 'rusty_blade', offhandId: 'oak_echo_bell', armorId: 'bard_linen_cloak', relicId: 'bronze_metronome' },
      selectedBagItemId: 'rusty_blade',
      bagSortRarity: false,
      activeFamiliars: ['chrono_sentinel'],
      skills: { p_harmonic_strike: 0, p_pitch_meditation: 0, g_overdrive: 0, g_riff_lifesteal: 0, c_dual_familiar: 0, c_symphonic_shield: 0 },
      babelCleared: [],
      abyssBestFloor: 0,
      activeTitleId: 'novice_bard',
      customUltimate: { instrument: 'piano', notes: ['Do', 'Mi', 'Sol', 'La', 'Sol', 'Mi', 'Re', 'Do'] },
      combatStance: 'major',
      inputViewMode: 'piano',
      combatCombo: 0,
      normalComboStep: 1,
      lastNormalAtkTime: 0,
      bagFilter: 'all',
      playerPos: { x: 0, z: 6.5 },
      targetPos: null,
      castAnimTimer: 0,
      slashAnimTimer: 0,
      encounterTransitioning: false,
      encounterCamTarget: null,
      parryState: { active: false, startTime: 0, duration: 1450, incomingDmg: 0, monster: null, rafId: null },
      keys: {},
      activeInteractable: null,
      currentChallenge: null
    };

    const SAVE_KEY = 'chronicles_arcane_symphony_3d_v6';

    function saveGameProgress() {
      try {
        localStorage.setItem(SAVE_KEY, JSON.stringify({
          currentBiome: gameState.currentBiome,
          level: gameState.level, exp: gameState.exp, sp: gameState.sp,
          hp: gameState.hp, maxHp: gameState.maxHp, mana: gameState.mana,
          materials: gameState.materials, equipped: gameState.equipped,
          activeFamiliars: gameState.activeFamiliars, skills: gameState.skills,
          babelCleared: gameState.babelCleared,
          abyssBestFloor: gameState.abyssBestFloor,
          activeTitleId: gameState.activeTitleId,
          customUltimate: gameState.customUltimate,
          gearState: gearCatalog.map(g => ({ id: g.id, owned: g.owned, level: g.level, durability: g.durability, maxDurability: g.maxDurability })),
          familiarState: familiarsList.map(f => ({ id: f.id, unlocked: f.unlocked, starLevel: f.starLevel || 1 })),
          openedChests: Object.values(biomeChestsMap).flat().filter(c => c.opened).map(c => c.id)
        }));
      } catch (e) {}
    }

    function loadGameProgress() {
      try {
        const raw = localStorage.getItem(SAVE_KEY);
        if (!raw) return;
        const d = JSON.parse(raw);
        if (d.currentBiome) gameState.currentBiome = d.currentBiome;
        gameState.level = d.level || 1;
        gameState.exp = d.exp || 0;
        gameState.sp = d.sp ?? 1;
        gameState.hp = d.hp || 130;
        gameState.maxHp = d.maxHp || 130;
        gameState.mana = d.mana ?? 70;
        if (d.materials) gameState.materials = { ore: 0, wood: 0, string: 0, thunder: 0, core: 0, ...d.materials };
        if (d.equipped) gameState.equipped = { weaponId: 'rusty_blade', offhandId: 'oak_echo_bell', armorId: 'bard_linen_cloak', relicId: 'bronze_metronome', ...d.equipped };
        if (Array.isArray(d.activeFamiliars)) gameState.activeFamiliars = d.activeFamiliars;
        if (d.skills) gameState.skills = { ...gameState.skills, ...d.skills };
        if (Array.isArray(d.babelCleared)) gameState.babelCleared = d.babelCleared;
        gameState.abyssBestFloor = d.abyssBestFloor || 0;
        if (d.activeTitleId) gameState.activeTitleId = d.activeTitleId;
        if (d.customUltimate) gameState.customUltimate = d.customUltimate;
        if (Array.isArray(d.gearState)) {
          d.gearState.forEach(s => { const t = gearCatalog.find(g => g.id === s.id); if (t) Object.assign(t, s); });
        }
        if (Array.isArray(d.familiarState)) {
          d.familiarState.forEach(s => { const t = familiarsList.find(f => f.id === s.id); if (t) { t.unlocked = s.unlocked; t.starLevel = s.starLevel || 1; } });
        }
        if (Array.isArray(d.openedChests)) {
          Object.values(biomeChestsMap).flat().forEach(c => { if (d.openedChests.includes(c.id)) c.opened = true; });
        }
      } catch (e) {}
    }

    document.getElementById('btn-reset-save').addEventListener('click', () => { localStorage.removeItem(SAVE_KEY); location.reload(); });

    function getEquippedWeapon()  { return gearCatalog.find(g => g.id === gameState.equipped.weaponId)  || null; }
    function getEquippedOffhand() { return gearCatalog.find(g => g.id === gameState.equipped.offhandId) || null; }
    function getEquippedArmor()   { return gearCatalog.find(g => g.id === gameState.equipped.armorId)   || null; }
    function getEquippedRelic()   { return gearCatalog.find(g => g.id === gameState.equipped.relicId)   || null; }
    function getActiveTitle()     { return abyssTitlesData.find(t => t.id === gameState.activeTitleId) || abyssTitlesData[0]; }

    function getItemStats(item) {
      if (!item) return { atk: 0, rawAtk: 0, def: 0, rawDef: 0, mpBonus: 0, isBroken: false };
      const isBroken = (item.slot === 'weapon' || item.slot === 'armor') && item.durability <= 0;
      const rawAtk = item.baseAtk + item.level * 8;
      const rawDef = item.baseDef + item.level * 4;
      return {
        atk: isBroken ? Math.max(2, Math.floor(rawAtk * 0.20)) : rawAtk,
        rawAtk,
        def: isBroken ? Math.max(1, Math.floor(rawDef * 0.25)) : rawDef,
        rawDef,
        mpBonus: item.mpBonus + item.level * 10,
        isBroken
      };
    }

    function getPlayerTotalStats() {
      const w = getEquippedWeapon(), oh = getEquippedOffhand(), ar = getEquippedArmor(), re = getEquippedRelic();
      const wS = getItemStats(w), ohS = getItemStats(oh), arS = getItemStats(ar), reS = getItemStats(re);
      const titleObj = getActiveTitle();
      const armorHpBonus = ar ? (
        ar.id === 'abyssal_requiem_mantle' ? 95 :
        ar.id === 'dragonscale_symphony_armor' ? 85 :
        ar.id === 'glacial_choir_vestments' ? 65 :
        ar.id === 'thunderplate_cuirass' ? 50 :
        ar.id === 'silver_resonance_mail' ? 30 : 0
      ) : 0;

      const equippedList = [w, oh, ar, re].filter(Boolean);
      const setCounts = { astral: 0, thunder: 0, glacial: 0 };
      equippedList.forEach(it => { if (it.setId && setCounts[it.setId] !== undefined) setCounts[it.setId]++; });

      let setAtkBonus = 0, setDefBonus = 0, setMpBonus = 0, setHpBonus = 0;
      if (setCounts.astral >= 2) { setAtkBonus += 18; setMpBonus += 35; }
      if (setCounts.thunder >= 2) { setAtkBonus += 15; }
      if (setCounts.glacial >= 2) { setDefBonus += 14; setHpBonus += 55; }

      const totalAtk = 6 + wS.atk + ohS.atk + arS.atk + reS.atk + setAtkBonus + titleObj.atk;
      const totalDef = 2 + wS.def + ohS.def + arS.def + reS.def + setDefBonus + titleObj.def;
      const maxMana = 100 + wS.mpBonus + ohS.mpBonus + arS.mpBonus + reS.mpBonus + setMpBonus + titleObj.mp;
      const effectiveMaxHp = gameState.maxHp + armorHpBonus + setHpBonus;
      const combatPower = totalAtk * 28 + totalDef * 22 + maxMana * 4 + effectiveMaxHp * 2 + gameState.level * 120;
      return {
        totalAtk, totalDef, maxMana, effectiveMaxHp, combatPower, setCounts,
        weapon: w, offhand: oh, armor: ar, relic: re, weaponBroken: wS.isBroken
      };
    }
