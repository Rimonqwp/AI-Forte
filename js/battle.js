/**
     * ============================================================================
     * 6. MUSICAL LISTENING BATTLE, PERFECT PARRY & BOSS PHASE 2 ENRAGE
     * ============================================================================
     */
    const challengeModal = document.getElementById('challenge-modal');
    const instrumentInputContainer = document.getElementById('instrument-input-container');
    const answerSlots = document.getElementById('answer-slots');
    const modalFeedback = document.getElementById('modal-feedback');
    const monsterCombatBar = document.getElementById('monster-combat-bar');
    const battleUltimatesBox = document.getElementById('battle-ultimates-box');
    const staffTabletBox = document.getElementById('staff-tablet-box');
    const btnBattleNormalAtk = document.getElementById('btn-battle-normal-attack');
    const parryOverlay = document.getElementById('parry-overlay');

    // --- PERFECT RHYTHM PARRY SYSTEM ---
    function startParryChallenge(monster, rawIncomingDmg) {
      gameState.parryState = {
        active: true,
        startTime: performance.now(),
        duration: 1450,
        incomingDmg: rawIncomingDmg,
        monster,
        rafId: null
      };
      parryOverlay.classList.remove('hidden');
      const ringEl = document.getElementById('parry-shrinking-ring');

      const tickParry = (now) => {
        if (!gameState.parryState.active) return;
        const elapsed = now - gameState.parryState.startTime;
        const t = Math.min(1, elapsed / gameState.parryState.duration);
        // Shrinks from 180px down to 60px; target golden ring is 96px (at t ≈ 0.70)
        const size = 180 - t * 120;
        ringEl.style.width = `${size}px`;
        ringEl.style.height = `${size}px`;

        if (t >= 1) {
          resolveParryAttempt(false);
        } else {
          gameState.parryState.rafId = requestAnimationFrame(tickParry);
        }
      };
      gameState.parryState.rafId = requestAnimationFrame(tickParry);
    }

    function resolveParryAttempt(playerPressed = true) {
      if (!gameState.parryState.active) return;
      const ps = gameState.parryState;
      ps.active = false;
      cancelAnimationFrame(ps.rafId);
      parryOverlay.classList.add('hidden');

      const elapsed = performance.now() - ps.startTime;
      const t = elapsed / ps.duration;
      // Target golden ring (96px) is around t = 0.70; Perfect window [0.56, 0.84], Good window [0.42, 0.94]
      const diff = Math.abs(t - 0.70);
      const isPerfect = playerPressed && diff <= 0.14;
      const isGood = playerPressed && !isPerfect && diff <= 0.25;

      if (isPerfect) {
        sound.playParrySFX(true);
        const stats = getPlayerTotalStats();
        const reflectDmg = Math.max(12, Math.round(stats.totalAtk * 0.65));
        ps.monster.hp -= reflectDmg;
        addMana(15);
        updateMonsterCombatBar(ps.monster);
        renderBattleUltimates();

        if (ps.monster.hp <= 0) {
          completeMonsterVictory(ps.monster, reflectDmg, false);
          return;
        }
        modalFeedback.className = 'rounded-xl p-2 text-center font-bold text-xs sm:text-sm bg-amber-950/95 text-amber-200 border border-amber-400 animate-pop';
        modalFeedback.textContent = `🛡️✨ PERFECT PARRY 完美音律格擋！完全彈開傷害，反彈 ${reflectDmg} 聲波並回復 +15 MP！`;
        modalFeedback.classList.remove('hidden');
      } else if (isGood) {
        sound.playParrySFX(false);
        const reduced = Math.max(2, Math.round(ps.incomingDmg * 0.35));
        applyDamageToPlayer(reduced);
        modalFeedback.className = 'rounded-xl p-2 text-center font-bold text-xs sm:text-sm bg-cyan-950/95 text-cyan-200 border border-cyan-400 animate-pop';
        modalFeedback.textContent = `🛡️ 音律格擋成功！減免 65% 傷害，僅受 ${reduced} 點餘波傷害！`;
        modalFeedback.classList.remove('hidden');
      } else {
        sound.playErrorSFX();
        applyDamageToPlayer(ps.incomingDmg);
        modalFeedback.className = 'rounded-xl p-2 text-center font-bold text-xs sm:text-sm bg-rose-950/95 text-rose-200 border border-rose-500 animate-pop';
        modalFeedback.textContent = `💥 未能格擋！遭到魔物聲波反擊扣除 ${ps.incomingDmg} HP！`;
        modalFeedback.classList.remove('hidden');
      }
    }

    function applyDamageToPlayer(rawIncoming) {
      let dmg = rawIncoming;
      if (gameState.barrier > 0) {
        const absorbed = Math.min(gameState.barrier, dmg);
        gameState.barrier -= absorbed;
        dmg -= absorbed;
      }
      gameState.hp = Math.max(10, gameState.hp - dmg);
      updateHUD();
    }

    document.getElementById('btn-trigger-parry').addEventListener('click', () => resolveParryAttempt(true));

    // --- BOSS PHASE 2 ENRAGE TRANSFORMATION ---
    function checkBossPhase2Enrage(monster) {
      if (monster.isBoss && !monster.enraged && monster.hp > 0 && monster.hp <= monster.maxHp * 0.5) {
        monster.enraged = true;
        monster.enrageCountdown = 2;
        monster.shield = Math.max(monster.shield, 2);
        monster.theory = 'chromatic';
        if (gameState.currentChallenge) gameState.currentChallenge.theory = 'chromatic';
        sound.playEncounterClimaxSFX();
        triggerScreenShake();
        renderInstrumentInputView();
        showToast(`🔥 警告！【${monster.name}】進入二階段狂暴！獲得 2 層護盾並開始詠唱終焉樂章！`, 'border-rose-500 text-rose-200');
      }
    }

    function syncBattleNormalAttackUI() {
      const step = gameState.normalComboStep;
      const names = ['第1段·根音斬 (0 MP)', '第2段·三度連擊 (0 MP)', '第3段·五度終結暴擊 (0 MP)'];
      document.getElementById('battle-normal-step').textContent = `${step} / 3 段`;
      document.getElementById('battle-normal-btn-title').textContent = `奧術普攻 · ${names[step - 1]}`;
    }

    btnBattleNormalAtk.addEventListener('click', () => {
      const ch = gameState.currentChallenge;
      if (!ch || ch.mode !== 'monster' || ch.solved || gameState.parryState.active) return;
      const monster = ch.entity;
      const step = gameState.normalComboStep;
      const stats = getPlayerTotalStats();

      const w = getEquippedWeapon();
      const inst = w && w.category === 'guitar' ? 'guitar' : 'piano';
      sound.playNormalAttackSFX(step, inst);

      const stepMult = step === 3 ? 1.25 : (step === 2 ? 0.90 : 0.72);
      const harmonicSkill = 1.0 + (gameState.skills.p_harmonic_strike || 0) * 0.15;
      let dmg = Math.max(8, Math.round(stats.totalAtk * stepMult * harmonicSkill));

      if (monster.shield > 0) {
        if (step === 3) monster.shield = Math.max(0, monster.shield - 1);
        dmg = Math.round(dmg * 0.7);
      }

      monster.hp -= dmg;
      checkBossPhase2Enrage(monster);
      updateMonsterCombatBar(monster);

      if (w) w.durability = Math.max(0, w.durability - 2);
      const mpGain = 18 + (gameState.activeFamiliars.includes('chrono_sentinel') ? 4 : 0);
      addMana(mpGain);
      updateHUD();
      renderBattleUltimates();

      gameState.normalComboStep = step >= 3 ? 1 : step + 1;
      syncBattleNormalAttackUI();

      if (monster.hp <= 0) {
        completeMonsterVictory(monster, dmg, false);
        return;
      }

      let counterMsg = '';
      if (monster.stunned > 0) {
        monster.stunned--;
        updateMonsterCombatBar(monster);
        counterMsg = '（魔物暈眩中，無法反擊！）';
      } else if (step === 3) {
        counterMsg = '（五度終結技震退魔物，打斷其反擊！）';
      } else {
        const rawIncoming = Math.max(4, Math.round(monster.atk * 0.65) - Math.floor(stats.totalDef * 0.5));
        applyDamageToPlayer(rawIncoming);
        counterMsg = `遭魔物反擊 -${rawIncoming} HP`;
      }

      modalFeedback.className = 'rounded-xl p-2 text-center font-bold text-xs sm:text-sm bg-sky-950/95 text-cyan-200 border border-cyan-400 animate-pop';
      modalFeedback.textContent = `⚔️ 奧術普攻第 ${step} 段命中！造成 ${dmg} 點傷害，回復 +${mpGain} MP！${counterMsg}`;
      modalFeedback.classList.remove('hidden');
    });

    function syncChallengeInstrumentButtons(inst) {
      const isGuitar = inst === 'guitar';
      document.getElementById('inst-piano').className = !isGuitar
        ? 'px-2 py-1 rounded text-[11px] font-black bg-amber-500 text-slate-950'
        : 'px-2 py-1 rounded text-[11px] font-bold text-slate-300';
      document.getElementById('inst-guitar').className = isGuitar
        ? 'px-2 py-1 rounded text-[11px] font-black bg-amber-500 text-slate-950'
        : 'px-2 py-1 rounded text-[11px] font-bold text-slate-300';
    }

    function drawTrebleStaffNotes(noteIds) {
      const sc = document.getElementById('staffCanvas');
      const sctx = sc.getContext('2d');
      sctx.clearRect(0, 0, sc.width, sc.height);
      const bottomLineY = 68, stepPx = 5.5;
      sctx.strokeStyle = '#94a3b8'; sctx.lineWidth = 1.5;
      for (let line = 0; line < 5; line++) {
        const y = bottomLineY - line * (stepPx * 2);
        sctx.beginPath(); sctx.moveTo(24, y); sctx.lineTo(sc.width - 24, y); sctx.stroke();
      }
      sctx.fillStyle = '#facc15'; sctx.font = '46px serif'; sctx.fillText('𝄞', 28, 70);
      noteIds.forEach((nId, idx) => {
        const nObj = sound.getNoteById(nId);
        if (!nObj) return;
        const nx = 115 + idx * 75;
        const ny = bottomLineY - (nObj.staffStep - 2) * stepPx;
        if (nObj.staffStep === 0) {
          sctx.strokeStyle = '#e2e8f0'; sctx.beginPath(); sctx.moveTo(nx - 14, ny); sctx.lineTo(nx + 14, ny); sctx.stroke();
        }
        sctx.fillStyle = '#38bdf8'; sctx.beginPath(); sctx.ellipse(nx, ny, 7.5, 5, -0.25, 0, Math.PI * 2); sctx.fill();
      });
    }

    function renderInstrumentInputView(eliminatedId = null) {
      const ch = gameState.currentChallenge;
      const allowBlackKeys = ch && (ch.theory === 'chromatic' || ch.theory === 'intervals' || ch.mode === 'babel' || ch.mode === 'abyss');

      if (gameState.inputViewMode === 'piano') {
        instrumentInputContainer.innerHTML = `
          <div class="text-xs font-bold text-amber-300 mb-1.5">🎹 12音律魔導琴鍵（${allowBlackKeys ? '已解鎖升記號 # 黑鍵！' : '本章節主要使用白鍵'}）：</div>
          <div class="relative bg-slate-950 p-2 rounded-xl border border-amber-600/50">
            <div id="black-keys-row" class="grid grid-cols-7 gap-1 mb-1"></div>
            <div id="white-keys-row" class="grid grid-cols-7 gap-1"></div>
          </div>
        `;
        const blackRow = document.getElementById('black-keys-row');
        const whiteRow = document.getElementById('white-keys-row');

        const blackSlots = ['Do#', 'Re#', null, 'Fa#', 'Sol#', 'La#', null];
        blackSlots.forEach(bId => {
          if (!bId) {
            blackRow.innerHTML += `<div></div>`;
          } else {
            const n = sound.getNoteById(bId);
            const dis = !allowBlackKeys || eliminatedId === bId;
            const btn = document.createElement('button');
            btn.disabled = dis;
            btn.className = dis
              ? 'py-2 rounded-lg bg-slate-900/50 border border-slate-800 text-slate-700 text-[10px] font-bold cursor-not-allowed'
              : 'py-2 rounded-lg bg-gradient-to-b from-slate-700 to-black border border-amber-500/80 text-amber-300 font-black text-[11px] shadow active:translate-y-0.5 cursor-pointer';
            btn.innerHTML = `<div>${n.solfege}</div><div class="text-[8px] opacity-75">${n.tab}</div>`;
            if (!dis) btn.addEventListener('click', () => handleNoteClick(bId));
            blackRow.appendChild(btn);
          }
        });

        sound.whiteNotes.forEach(n => {
          const dis = eliminatedId === n.id;
          const btn = document.createElement('button');
          btn.disabled = dis;
          btn.className = dis
            ? 'py-3 rounded-lg bg-slate-900 text-slate-700 border border-slate-800 text-xs font-bold opacity-40'
            : 'py-3 rounded-lg bg-gradient-to-b from-stone-100 to-stone-300 hover:from-white hover:to-amber-100 text-slate-950 font-black text-xs shadow border border-amber-500 active:translate-y-0.5 cursor-pointer';
          btn.innerHTML = `<div>${n.solfege}</div><div class="text-[9px] text-slate-600">${n.pitch}</div>`;
          if (!dis) btn.addEventListener('click', () => handleNoteClick(n.id));
          whiteRow.appendChild(btn);
        });
      } else {
        const stringNames = ['e (1弦)', 'B (2弦)', 'G (3弦)', 'D (4弦)', 'A (5弦)', 'E (6弦)'];
        const notesToShow = allowBlackKeys ? sound.chromaticNotes : sound.whiteNotes;

        let html = `
          <div class="text-xs font-bold text-amber-300 mb-1.5">🎸 結他六線譜（TAB）指板視圖 — 點擊弦格奏出魔導和弦：</div>
          <div class="bg-stone-950 p-2 rounded-xl border border-amber-600/50 overflow-x-auto">
            <div class="min-w-[440px] space-y-1">
              <div class="grid grid-cols-6 gap-1 text-[10px] font-mono text-amber-400/80 border-b border-stone-800 pb-1">
                <span>弦線 \\ 品格</span><span>空弦 (0)</span><span>第1格</span><span>第2格</span><span>第3格</span><span>第4格</span>
              </div>
        `;

        for (let sIdx = 0; sIdx < 6; sIdx++) {
          html += `<div class="grid grid-cols-6 gap-1 items-center">
            <span class="text-[10px] font-bold text-slate-400 whitespace-nowrap">${stringNames[sIdx]}</span>`;
          for (let fret = 0; fret <= 4; fret++) {
            const matched = notesToShow.find(n => n.stringIdx === sIdx && n.fret === fret && eliminatedId !== n.id);
            if (matched) {
              html += `<button onclick="handleNoteClick('${matched.id}')" class="py-1 rounded bg-amber-900/80 hover:bg-amber-600 border border-amber-400/80 text-amber-100 font-black text-[10px] whitespace-nowrap transition">
                ${fret} (${matched.solfege})
              </button>`;
            } else {
              html += `<div class="h-5 flex items-center justify-center"><div class="w-full h-0.5 bg-stone-700"></div></div>`;
            }
          }
          html += `</div>`;
        }
        html += `</div></div>`;
        instrumentInputContainer.innerHTML = html;
      }
    }

    document.getElementById('view-piano-keys').addEventListener('click', () => {
      gameState.inputViewMode = 'piano';
      document.getElementById('view-piano-keys').className = 'px-2 py-1 rounded text-[11px] font-black bg-cyan-500 text-slate-950';
      document.getElementById('view-guitar-tab').className = 'px-2 py-1 rounded text-[11px] font-bold text-slate-300';
      renderInstrumentInputView();
    });
    document.getElementById('view-guitar-tab').addEventListener('click', () => {
      gameState.inputViewMode = 'guitar';
      document.getElementById('view-guitar-tab').className = 'px-2 py-1 rounded text-[11px] font-black bg-cyan-500 text-slate-950';
      document.getElementById('view-piano-keys').className = 'px-2 py-1 rounded text-[11px] font-bold text-slate-300';
      renderInstrumentInputView();
    });

    function renderBattleUltimates() {
      const grid = document.getElementById('battle-ultimates-grid');
      grid.innerHTML = '';
      musicUltimates.forEach(u => {
        const can = gameState.mana >= u.cost;
        const btn = document.createElement('button');
        btn.disabled = !can;
        btn.className = can
          ? `px-2 py-1.5 rounded-lg bg-gradient-to-r ${u.btnGrad} border text-[11px] font-black text-amber-100 flex items-center justify-between`
          : `px-2 py-1.5 rounded-lg bg-slate-950 border border-slate-800 text-[11px] text-slate-600 flex items-center justify-between cursor-not-allowed`;
        btn.innerHTML = `<span>${u.icon} ${u.name}</span><span>${u.cost}MP</span>`;
        btn.addEventListener('click', () => triggerUltimate(u.id));
        grid.appendChild(btn);
      });
    }

    function updateMonsterCombatBar(monster) {
      document.getElementById('monster-hp-fill').style.width = `${Math.max(0, Math.round((monster.hp / monster.maxHp) * 100))}%`;
      document.getElementById('monster-hp-text').textContent = `${Math.max(0, monster.hp)}/${monster.maxHp}`;
      const shEl = document.getElementById('monster-shield-badge');
      const stEl = document.getElementById('monster-stun-badge');
      const enEl = document.getElementById('boss-enrage-badge');
      if (monster.shield > 0) { shEl.textContent = `🛡️ 護盾 x${monster.shield}`; shEl.classList.remove('hidden'); } else shEl.classList.add('hidden');
      if (monster.stunned > 0) { stEl.textContent = `⚡ 暈眩 (${monster.stunned}回合)`; stEl.classList.remove('hidden'); } else stEl.classList.add('hidden');
      if (monster.enraged) {
        enEl.textContent = `🔥 二階段狂暴 · 終焉詠唱 (${monster.enrageCountdown}回合)`;
        enEl.classList.remove('hidden');
      } else {
        enEl.classList.add('hidden');
      }
      document.getElementById('combat-combo-count').textContent = gameState.combatCombo;
    }

    function generateSequenceByTheory(theory, count) {
      if (theory === 'chromatic') {
        const pool = ['Do', 'Do#', 'Re', 'Re#', 'Mi', 'Fa', 'Fa#', 'Sol', 'Sol#', 'La', 'La#', 'Si'];
        return Array.from({ length: count }, () => pool[Math.floor(Math.random() * pool.length)]);
      } else if (theory === 'intervals') {
        const intervalPairs = [['Do', 'Mi'], ['Do', 'Sol'], ['Re', 'La'], ['Fa', "Do'"], ['Mi', 'Si'], ['Do', 'Fa']];
        return intervalPairs[Math.floor(Math.random() * intervalPairs.length)];
      }
      return Array.from({ length: count }, () => sound.whiteNotes[Math.floor(Math.random() * sound.whiteNotes.length)].id);
    }

    function setStance(stance) {
      gameState.combatStance = stance;
      document.getElementById('stance-major').className = stance === 'major'
        ? 'px-2 py-1 rounded text-[11px] font-black bg-amber-500 text-slate-950'
        : 'px-2 py-1 rounded text-[11px] font-bold text-slate-300';
      document.getElementById('stance-minor').className = stance === 'minor'
        ? 'px-2 py-1 rounded text-[11px] font-black bg-indigo-500 text-white'
        : 'px-2 py-1 rounded text-[11px] font-bold text-indigo-300';
    }
    document.getElementById('stance-major').addEventListener('click', () => { setStance('major'); sound.playChord(261.63, 'major', 'piano'); });
    document.getElementById('stance-minor').addEventListener('click', () => { setStance('minor'); sound.playChord(220.00, 'minor', 'piano'); });

    function openSealedChestChallenge(chest) {
      if (chest.opened) {
        showToast('💎 此音律寶箱已被開啟過了！');
        return;
      }
      const targetSeq = generateSequenceByTheory(chest.theory, chest.noteCount);
      gameState.currentChallenge = {
        mode: 'chest', theory: chest.theory, chestData: chest,
        targetSeq, userSeq: [], instrument: 'piano', solved: false
      };
      setupChallengeModalUI({
        avatar: '💎', name: chest.name,
        title: `封印音律寶箱解鎖（${chest.noteCount} 音共鳴密碼）`,
        dialogue: '「聆聽寶箱水晶發出的共鳴密碼並完整重現，即可開啟寶箱獲得 SR / SSR 稀有神兵！」',
        showMonsterBar: false, showStaff: false, showNormalAtkBtn: false, theory: chest.theory
      });
    }

    function startMentorTrial(npc, theoryMode = 'white') {
      const targetSeq = generateSequenceByTheory(theoryMode, 2);
      gameState.currentChallenge = { mode: 'npc', theory: theoryMode, targetSeq, userSeq: [], instrument: 'piano', solved: false };
      setupChallengeModalUI({
        avatar: npc.avatar, name: npc.name,
        title: theoryMode === 'chromatic' ? '12 音半音階試煉' : (theoryMode === 'intervals' ? '星界音程試煉' : '魔導基礎音階試煉'),
        dialogue: '「凝神聆聽我奏響的音符序列，然後以你的魔導器重現這段旋律！」',
        showMonsterBar: false, showStaff: false, showNormalAtkBtn: false, theory: theoryMode
      });
    }

    function startSightReadTrial(npc) {
      const targetSeq = generateSequenceByTheory('white', 2);
      gameState.currentChallenge = { mode: 'sightread', theory: 'white', targetSeq, userSeq: [], instrument: 'piano', solved: false };
      setupChallengeModalUI({
        avatar: '📜', name: npc.name, title: '高音譜號五線譜識譜試煉',
        dialogue: '「觀察上方石碑五線譜上顯示的兩個音符位置，在魔導琴鍵或結他指板上彈出它們！」',
        showMonsterBar: false, showStaff: true, showNormalAtkBtn: false, theory: 'white'
      });
      drawTrebleStaffNotes(targetSeq);
    }

    function openBabelChallenge(babelFloor) {
      gameState.currentChallenge = {
        mode: 'babel', theory: 'chromatic', babelData: babelFloor,
        targetSeq: [...babelFloor.notes], userSeq: [], instrument: babelFloor.instrument, solved: false
      };
      setupChallengeModalUI({
        avatar: '🗼', name: babelFloor.title, title: `巴別音律之塔 第 ${babelFloor.floor} 層`,
        dialogue: `「請完整重現【${babelFloor.composer}】的經典樂句（共 ${babelFloor.notes.length} 音）！」`,
        showMonsterBar: false, showStaff: false, showNormalAtkBtn: false, theory: 'chromatic'
      });
    }

    function openMonsterBattle(monster, openingSlashDmg = 0) {
      monster.hp = monster.maxHp;
      monster.shield = monster.isBoss ? (monster.id === 'boss_seraphiel' ? 3 : 2) : (monster.lv >= 3 ? 1 : 0);
      monster.stunned = 0;
      monster.enraged = false;
      monster.enrageCountdown = 0;

      if (openingSlashDmg > 0) {
        monster.hp = Math.max(12, monster.hp - openingSlashDmg);
      }

      const initStats = getPlayerTotalStats();
      if (initStats.setCounts && initStats.setCounts.glacial >= 4) {
        gameState.barrier = Math.max(gameState.barrier, 50);
        updateHUD();
      }

      gameState.combatCombo = 0;
      const targetSeq = generateSequenceByTheory(monster.theory, monster.noteCount);

      gameState.currentChallenge = {
        mode: 'monster', theory: monster.theory, entity: monster,
        targetSeq, userSeq: [], instrument: monster.instrument, solved: false
      };

      const introText = openingSlashDmg > 0
        ? `⚡ 奧術音刃先制斬擊已造成 -${openingSlashDmg} 傷害！【${monster.name}】奏出了反擊音律，快聽音按鍵或揮動奧術普攻！`
        : `【${monster.name}】發動了音律攻勢！聆聽音符並按下對應琴鍵反擊！`;

      setupChallengeModalUI({
        avatar: monster.avatar, name: `Lv.${monster.lv} ${monster.name}`,
        title: `音律共鳴對決 (${monster.instrument === 'guitar' ? '🎸結他聲波' : (monster.instrument === 'organ' ? '🎹管風琴' : '🎹鋼琴聲波')})`,
        dialogue: introText,
        showMonsterBar: true, showStaff: false, showNormalAtkBtn: true, theory: monster.theory, affinity: monster.affinity
      });
      updateMonsterCombatBar(monster);
    }

    function setupChallengeModalUI(opts) {
      document.getElementById('modal-npc-avatar').textContent = opts.avatar;
      document.getElementById('modal-npc-name').textContent = opts.name;
      document.getElementById('modal-quest-title').textContent = opts.title;
      document.getElementById('modal-dialogue').textContent = opts.dialogue;
      modalFeedback.classList.add('hidden');
      parryOverlay.classList.add('hidden');

      const theoryMap = { white: 'C大調白鍵', chromatic: '12音半音階(#)', intervals: '星界音程' };
      document.getElementById('modal-theory-badge').textContent = theoryMap[opts.theory] || '音律試煉';

      const affBadge = document.getElementById('modal-affinity-badge');
      if (opts.affinity) {
        affBadge.textContent = opts.affinity === 'major' ? '☀️ 大調弱點 (1.5x)' : '🌙 小調弱點 (1.5x)';
        affBadge.className = opts.affinity === 'major'
          ? 'text-[10px] font-black px-2 py-0.5 rounded border bg-amber-950 text-amber-300 border-amber-500'
          : 'text-[10px] font-black px-2 py-0.5 rounded border bg-indigo-950 text-indigo-300 border-indigo-400';
        affBadge.classList.remove('hidden');
      } else {
        affBadge.classList.add('hidden');
      }

      if (opts.showNormalAtkBtn) {
        btnBattleNormalAtk.classList.remove('hidden');
        syncBattleNormalAttackUI();
      } else {
        btnBattleNormalAtk.classList.add('hidden');
      }

      if (opts.showMonsterBar) {
        monsterCombatBar.classList.remove('hidden');
        battleUltimatesBox.classList.remove('hidden');
        renderBattleUltimates();
      } else {
        monsterCombatBar.classList.add('hidden');
        battleUltimatesBox.classList.add('hidden');
      }

      if (opts.showStaff) staffTabletBox.classList.remove('hidden');
      else staffTabletBox.classList.add('hidden');

      const ch = gameState.currentChallenge;
      let eliminatedId = null;
      if (gameState.activeFamiliars.includes('nocturne_owl') && ch.mode === 'monster') {
        const wrongPool = sound.whiteNotes.filter(n => !ch.targetSeq.includes(n.id));
        if (wrongPool.length > 0) eliminatedId = wrongPool[0].id;
      }

      const relic = getEquippedRelic();
      if (relic && relic.id === 'astral_staff_crest' && ch.targetSeq.length > 0) {
        ch.userSeq = [ch.targetSeq[0]];
      }

      syncChallengeInstrumentButtons(ch.instrument);
      renderInstrumentInputView(eliminatedId);
      renderAnswerSlots();
      challengeModal.classList.remove('hidden');

      if (!opts.showStaff) setTimeout(() => sound.playSequence(ch.targetSeq, ch.instrument), 260);
    }

    function renderAnswerSlots() {
      const ch = gameState.currentChallenge;
      if (!ch) return;
      answerSlots.innerHTML = '';
      for (let i = 0; i < ch.targetSeq.length; i++) {
        const val = ch.userSeq[i];
        const slot = document.createElement('div');
        slot.className = val
          ? 'px-2 h-7 rounded-lg bg-amber-500/20 border border-amber-400 flex items-center justify-center font-black text-amber-200 text-xs animate-pop'
          : 'w-8 h-7 rounded-lg bg-slate-950 border border-dashed border-slate-600 flex items-center justify-center text-slate-500 text-xs';
        slot.textContent = val || '?';
        answerSlots.appendChild(slot);
      }
    }

    window.handleNoteClick = function(noteId) {
      const ch = gameState.currentChallenge;
      if (!ch || ch.solved || gameState.parryState.active) return;
      const noteObj = sound.getNoteById(noteId);
      if (noteObj) sound.playNote(noteObj.freq, ch.instrument, 0.75);
      if (ch.userSeq.length >= ch.targetSeq.length) return;
      ch.userSeq.push(noteId);
      renderAnswerSlots();
      if (ch.userSeq.length === ch.targetSeq.length) setTimeout(evaluateChallengeAnswer, 260);
    };

    function completeMonsterVictory(monster, finalDmg, viaUltimate = false) {
      gameState.currentChallenge.solved = true;
      sound.playSuccessSFX();
      addMana(monster.rewardMana);
      addExp(monster.rewardExp);

      const owl = familiarsList.find(f => f.id === 'nocturne_owl');
      const gryphon = familiarsList.find(f => f.id === 'chord_gryphon');
      if (gryphon && !gryphon.unlocked) { gryphon.unlocked = true; showToast('🦅 擊敗魔物，解鎖星界樂靈【烈焰和弦獅鷲】！'); }
      if (monster.isBoss && owl && !owl.unlocked) owl.unlocked = true;

      const matSummary = [];
      Object.keys(monster.rewardMats).forEach(k => {
        if (monster.rewardMats[k] > 0) {
          gameState.materials[k] += monster.rewardMats[k];
          const names = { ore: '🪨礦石', wood: '🪵古木', string: '✨琴弦', thunder: '⚡雷霆石', core: '💠結晶' };
          matSummary.push(`${names[k]}+${monster.rewardMats[k]}`);
        }
      });

      monster.respawnTimer = monster.isBoss ? 25 : 14;
      monster.hp = monster.maxHp;
      monster.enraged = false;
      build3DBiome(gameState.currentBiome, true);

      modalFeedback.className = 'rounded-xl p-2.5 text-center font-bold text-xs sm:text-sm bg-emerald-950/95 text-emerald-200 border border-emerald-500 animate-pop';
      modalFeedback.textContent = `🏆 ${viaUltimate ? '奧義終結' : '音律共鳴'} ${finalDmg} 傷害！擊敗【${monster.name}】！獲得 +${monster.rewardExp} EXP 與 ${matSummary.join(' ')}`;
      modalFeedback.classList.remove('hidden');
      setTimeout(() => challengeModal.classList.add('hidden'), 1800);
    }

    function evaluateChallengeAnswer() {
      const ch = gameState.currentChallenge;
      const isCorrect = ch.userSeq.every((val, idx) => val === ch.targetSeq[idx]);

      if (isCorrect) {
        sound.playSuccessSFX();
        if (ch.mode === 'npc' || ch.mode === 'sightread') {
          ch.solved = true;
          addMana(45);
          addExp(65);
          if (ch.mode === 'sightread') {
            const owl = familiarsList.find(f => f.id === 'nocturne_owl');
            if (owl && !owl.unlocked) { owl.unlocked = true; showToast('🦉 完成石碑識譜，解鎖【銀翼音梟·諾克圖】！'); }
          }
          modalFeedback.className = 'rounded-xl p-2.5 text-center font-bold text-xs sm:text-sm bg-emerald-950/95 text-emerald-200 border border-emerald-500 animate-pop';
          modalFeedback.textContent = '✨ 完美共鳴！恢復 +45 MP 並獲得 +65 經驗！';
          modalFeedback.classList.remove('hidden');
          setTimeout(() => challengeModal.classList.add('hidden'), 1500);
        } else if (ch.mode === 'chest') {
          ch.solved = true;
          const chest = ch.chestData;
          chest.opened = true;
          const pool = chest.rewardGearPool || [];
          const unowned = pool.map(id => gearCatalog.find(g => g.id === id)).filter(g => g && !g.owned);
          const rewardGear = unowned.length > 0 ? unowned[0] : gearCatalog.find(g => g.id === pool[0]);
          let lootMsg = '';
          if (rewardGear && !rewardGear.owned) {
            rewardGear.owned = true;
            gameState.selectedBagItemId = rewardGear.id;
            lootMsg = `獲得 [${rewardGear.rarity}] 神兵【${rewardGear.name}】！`;
          } else {
            gameState.materials.ore += 5;
            gameState.materials.wood += 4;
            gameState.materials.string += 3;
            lootMsg = '獲得 🪨礦石+5 🪵古木+4 ✨琴弦+3！';
          }
          if (chest.rewardCore > 0) {
            gameState.materials.core += chest.rewardCore;
            lootMsg += ` 💠魔王結晶+${chest.rewardCore}！`;
          }
          addExp(90);
          build3DBiome(gameState.currentBiome, true);
          modalFeedback.className = 'rounded-xl p-2.5 text-center font-bold text-xs sm:text-sm bg-emerald-950/95 text-emerald-200 border border-emerald-400 animate-pop';
          modalFeedback.textContent = `💎 寶箱封印解除！${lootMsg}`;
          modalFeedback.classList.remove('hidden');
          setTimeout(() => challengeModal.classList.add('hidden'), 1800);
        } else if (ch.mode === 'abyss') {
          ch.solved = true;
          const fl = ch.abyssFloor;
          gameState.abyssBestFloor = Math.max(gameState.abyssBestFloor, fl);
          gameState.materials.ore += 3 + Math.floor(fl / 2);
          gameState.materials.wood += 2 + Math.floor(fl / 2);
          gameState.materials.string += 2;
          let bonusNote = '';
          if (fl % 3 === 0) {
            gameState.sp += 1;
            gameState.materials.core += 1;
            bonusNote = ' ＋ ✦ 天賦點 +1 SP ＆ 💠結晶 +1！';
          }
          addExp(80 + fl * 20);
          const newlyUnlockedTitle = abyssTitlesData.find(t => t.reqFloor === fl);
          if (newlyUnlockedTitle) {
            showToast(`🎖️ 解鎖全新榮耀稱號【${newlyUnlockedTitle.name}】！`);
          }
          modalFeedback.className = 'rounded-xl p-2.5 text-center font-bold text-xs sm:text-sm bg-fuchsia-950/95 text-fuchsia-200 border border-fuchsia-400 animate-pop';
          modalFeedback.textContent = `🌀 深淵第 ${fl} 層征服成功！獲得海量經驗與素材${bonusNote}`;
          modalFeedback.classList.remove('hidden');
          setTimeout(() => { challengeModal.classList.add('hidden'); renderAbyssModal(); abyssModal.classList.remove('hidden'); }, 1650);
        } else if (ch.mode === 'babel') {
          ch.solved = true;
          const b = ch.babelData;
          const firstClear = !gameState.babelCleared.includes(b.floor);
          if (firstClear) {
            gameState.babelCleared.push(b.floor);
            gameState.sp += b.rewardSP;
            Object.keys(b.rewardMats).forEach(k => gameState.materials[k] += (b.rewardMats[k] || 0));
            const owl = familiarsList.find(f => f.id === 'nocturne_owl');
            if (owl && !owl.unlocked) owl.unlocked = true;
          }
          addMana(60); addExp(120);
          modalFeedback.className = 'rounded-xl p-2.5 text-center font-bold text-xs sm:text-sm bg-amber-950/95 text-amber-200 border border-amber-400 animate-pop';
          modalFeedback.textContent = firstClear
            ? `🗼 名曲通關！獲得 +${b.rewardSP} 天賦點 (SP) 與古典寶藏素材！`
            : `🗼 再次完美重現名曲！獲得 +60 MP 與 +120 EXP！`;
          modalFeedback.classList.remove('hidden');
          setTimeout(() => challengeModal.classList.add('hidden'), 1700);
        } else if (ch.mode === 'monster') {
          const monster = ch.entity;
          const stats = getPlayerTotalStats();
          gameState.combatCombo += 1;

          let mult = 1.0 + Math.min(0.4, gameState.combatCombo * 0.08);
          let tag = '';
          if (gameState.combatStance === monster.affinity) { mult *= 1.5; tag += '【屬性弱點 1.5x!】'; }
          if (stats.weapon && stats.weapon.affinity === gameState.combatStance) mult *= 1.2;

          const owlFam = familiarsList.find(f => f.id === 'nocturne_owl');
          const owlStarMult = 1 + ((owlFam ? owlFam.starLevel : 1) - 1) * 0.35;
          if (gameState.activeFamiliars.includes('nocturne_owl') && gameState.combatStance === 'minor') mult *= (1 + 0.2 * owlStarMult);

          if (stats.setCounts && stats.setCounts.thunder >= 2 && gameState.combatStance === 'minor') mult *= 1.18;
          if (stats.setCounts && stats.setCounts.thunder >= 4) { mult *= 1.28; tag += '【狂雷4件套!】'; }
          if (stats.setCounts && stats.setCounts.glacial >= 4 && gameState.combatStance === 'major') { mult *= 1.25; tag += '【永凍4件套!】'; }

          const harmLv = gameState.skills.p_harmonic_strike || 0;
          if (harmLv > 0) mult *= (1 + harmLv * 0.15);
          const overLv = gameState.skills.g_overdrive || 0;
          if (overLv > 0 && stats.weapon && (stats.weapon.durability / stats.weapon.maxDurability < 0.4 || stats.weapon.category === 'guitar')) {
            mult *= (1 + overLv * 0.22); tag += '【狂雷超載!】';
          }

          let dmg = Math.round(stats.totalAtk * mult);
          if (gameState.activeFamiliars.includes('chord_gryphon')) {
            const gryphonFam = familiarsList.find(f => f.id === 'chord_gryphon');
            const gMult = 0.45 + ((gryphonFam ? gryphonFam.starLevel : 1) - 1) * 0.15;
            dmg += Math.round(stats.totalAtk * gMult);
            tag += '【獅鷲追擊!】';
          }

          if (monster.shield > 0) {
            const breakAmt = 1 + (harmLv > 0 ? 1 : 0);
            monster.shield = Math.max(0, monster.shield - breakAmt);
            dmg = Math.round(dmg * 0.65);
            tag += `【擊碎護盾!】`;
            if (monster.enraged && monster.shield === 0) {
              monster.enraged = false;
              monster.enrageCountdown = 0;
              tag += '【打斷狂暴詠唱!】';
            }
          }

          monster.hp -= dmg;
          checkBossPhase2Enrage(monster);
          updateMonsterCombatBar(monster);

          const w = getEquippedWeapon();
          if (w) w.durability = Math.max(0, w.durability - Math.max(2, Math.floor(monster.durabilityCost * 0.5)));

          const chronoFam = familiarsList.find(f => f.id === 'chrono_sentinel');
          const cBonus = 6 + ((chronoFam ? chronoFam.starLevel : 1) - 1) * 3;
          let mpGain = 16
            + (gameState.activeFamiliars.includes('chrono_sentinel') ? cBonus : 0)
            + (gameState.skills.p_pitch_meditation || 0) * 8
            + ((stats.setCounts && stats.setCounts.astral >= 4) ? 8 : 0);
          addMana(mpGain);

          const lifeLv = gameState.skills.g_riff_lifesteal || 0;
          if (lifeLv > 0) healPlayer(lifeLv * 12);

          updateHUD();
          renderBattleUltimates();

          if (monster.hp <= 0) {
            completeMonsterVictory(monster, dmg, false);
          } else {
            ch.targetSeq = generateSequenceByTheory(monster.theory, monster.noteCount);
            ch.userSeq = [];
            renderAnswerSlots();
            modalFeedback.className = 'rounded-xl p-2 text-center font-bold text-xs sm:text-sm bg-cyan-950/95 text-cyan-200 border border-cyan-400 animate-pop';
            modalFeedback.textContent = `⚔️ 奏出和聲斬擊造成 ${dmg} 點傷害！${tag}（魔物將於 1 秒後反擊...）`;
            modalFeedback.classList.remove('hidden');
            setTimeout(() => { if (gameState.currentChallenge && !gameState.currentChallenge.solved) sound.playSequence(ch.targetSeq, ch.instrument); }, 950);
          }
        }
      } else {
        sound.playErrorSFX();
        gameState.combatCombo = 0;
        if (ch.mode === 'monster') {
          const monster = ch.entity;
          updateMonsterCombatBar(monster);
          if (monster.stunned > 0) {
            monster.stunned -= 1;
            updateMonsterCombatBar(monster);
            modalFeedback.className = 'rounded-xl p-2 text-center font-bold text-xs sm:text-sm bg-cyan-950/95 text-cyan-200 border border-cyan-500 animate-pop';
            modalFeedback.textContent = '⚡ 音符偏差，但魔物仍處於暈眩無法反擊！';
            modalFeedback.classList.remove('hidden');
          } else {
            const stats = getPlayerTotalStats();
            const ar = getEquippedArmor();
            if (ar) ar.durability = Math.max(0, ar.durability - 4);
            let rawIncoming = Math.max(4, monster.atk - stats.totalDef);

            // Boss Phase 2 Enrage Countdown Check
            if (monster.enraged) {
              monster.enrageCountdown--;
              updateMonsterCombatBar(monster);
              if (monster.enrageCountdown <= 0) {
                rawIncoming = Math.round(rawIncoming * 1.9);
                monster.enrageCountdown = 2;
                showToast('🔥 大魔王釋放【終焉沉默樂章】！造成毀滅性衝擊！', 'border-rose-500 text-rose-200');
              }
            }

            // Trigger Perfect Rhythm Parry Challenge!
            startParryChallenge(monster, rawIncoming);
          }
        } else {
          modalFeedback.className = 'rounded-xl p-2 text-center font-bold text-xs sm:text-sm bg-rose-950/95 text-rose-200 border border-rose-500 animate-pop';
          modalFeedback.textContent = '🎵 音符未完全吻合，請點擊「重播目標旋律」再試一次！';
          modalFeedback.classList.remove('hidden');
        }
        ch.userSeq = [];
        renderAnswerSlots();
      }
    }

    document.getElementById('inst-piano').addEventListener('click', () => {
      if (!gameState.currentChallenge) return;
      gameState.currentChallenge.instrument = 'piano';
      syncChallengeInstrumentButtons('piano');
      sound.playSequence(gameState.currentChallenge.targetSeq, 'piano');
    });
    document.getElementById('inst-guitar').addEventListener('click', () => {
      if (!gameState.currentChallenge) return;
      gameState.currentChallenge.instrument = 'guitar';
      syncChallengeInstrumentButtons('guitar');
      sound.playSequence(gameState.currentChallenge.targetSeq, 'guitar');
    });
    document.getElementById('btn-play-target').addEventListener('click', () => {
      if (gameState.currentChallenge) sound.playSequence(gameState.currentChallenge.targetSeq, gameState.currentChallenge.instrument);
    });
    document.getElementById('btn-clear-answer').addEventListener('click', () => {
      if (gameState.currentChallenge && !gameState.currentChallenge.solved) {
        gameState.currentChallenge.userSeq = [];
        renderAnswerSlots();
      }
    });
    document.getElementById('btn-close-modal').addEventListener('click', () => {
      if (gameState.parryState.active) {
        gameState.parryState.active = false;
        cancelAnimationFrame(gameState.parryState.rafId);
        parryOverlay.classList.add('hidden');
      }
      challengeModal.classList.add('hidden');
      gameState.currentChallenge = null;
    });
