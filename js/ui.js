/**
     * ============================================================================
     * 4. MOBILE RPG TWO-COLUMN CHARACTER & SQUARE EQUIPMENT SLOTS + BACKPACK UI
     * ============================================================================
     */
    const bagModal = document.getElementById('bag-modal');
    const forgeModal = document.getElementById('forge-modal');

    function getRarityBadgeHTML(rarity) {
      const colors = {
        SSR: 'bg-gradient-to-r from-amber-400 to-yellow-200 text-slate-950',
        SR:  'bg-purple-500 text-white',
        R:   'bg-sky-500 text-slate-950',
        N:   'bg-slate-600 text-slate-100'
      };
      return `<span class="px-1 py-0.2 rounded text-[9px] font-epic font-black ${colors[rarity] || colors.N}">${rarity}</span>`;
    }

    function bindSquareSlotDragEvents() {
      ['weapon', 'offhand', 'armor', 'relic'].forEach(slotName => {
        const slotEl = document.getElementById(`sq-slot-${slotName}`);
        slotEl.addEventListener('dragover', e => { e.preventDefault(); slotEl.classList.add('drag-over'); });
        slotEl.addEventListener('dragleave', () => slotEl.classList.remove('drag-over'));
        slotEl.addEventListener('drop', e => {
          e.preventDefault();
          slotEl.classList.remove('drag-over');
          const draggedItemId = e.dataTransfer.getData('text/plain');
          const item = gearCatalog.find(g => g.id === draggedItemId);
          if (!item) return;
          if (item.slot !== slotName) {
            showToast(`⚠️ 該裝備屬於【${getSlotChineseName(item.slot)}】，請拖放至對應正方形裝備格！`, 'border-rose-500 text-rose-200');
            return;
          }
          gameState.equipped[`${slotName}Id`] = item.id;
          gameState.selectedBagItemId = item.id;
          sound.playForgeSFX();
          showToast(`✦ 已穿戴 [${item.rarity}]【${item.name}】！`);
          updateHUD();
          renderBagModal();
        });
      });
    }

    function getSlotChineseName(slot) {
      const map = { weapon: '主手魔導器', offhand: '副手共鳴器', armor: '聖詠法袍', relic: '奧術聖印' };
      return map[slot] || slot;
    }

    function renderBagModal() {
      const stats = getPlayerTotalStats();

      document.getElementById('bag-mat-ore').textContent = gameState.materials.ore;
      document.getElementById('bag-mat-wood').textContent = gameState.materials.wood;
      document.getElementById('bag-mat-string').textContent = gameState.materials.string;
      document.getElementById('bag-mat-thunder').textContent = gameState.materials.thunder;
      document.getElementById('bag-mat-core').textContent = gameState.materials.core;

      document.getElementById('armory-total-cp').textContent = stats.combatPower.toLocaleString();
      document.getElementById('armory-stat-atk').textContent = `${stats.totalAtk}${stats.weaponBroken ? '(損)' : ''}`;
      document.getElementById('armory-stat-def').textContent = stats.totalDef;
      document.getElementById('armory-stat-mp').textContent = stats.maxMana;
      document.getElementById('armory-stat-hp').textContent = stats.effectiveMaxHp;

      const setListEl = document.getElementById('armory-set-list');
      const activeSetLines = [];
      Object.keys(stats.setCounts).forEach(sKey => {
        const cnt = stats.setCounts[sKey];
        if (cnt >= 2) {
          const sInfo = gearSetsData[sKey];
          activeSetLines.push(`<div class="${sInfo.color} font-bold">★ ${sInfo.name} (${cnt}/4)：${sInfo.bonus2}</div>`);
          if (cnt >= 4) activeSetLines.push(`<div class="text-emerald-300 font-black pl-3">✦ ${sInfo.bonus4}</div>`);
        }
      });
      setListEl.innerHTML = activeSetLines.length > 0
        ? activeSetLines.join('')
        : '<span class="text-slate-500">穿戴 2 件或 4 件同系列裝備（星詠 / 狂雷 / 永凍）可啟動共鳴套裝效果！</span>';

      const w = stats.weapon;
      if (w) {
        const pct = Math.round((w.durability / w.maxDurability) * 100);
        document.getElementById('armory-dur-text').textContent = `${w.durability}/${w.maxDurability} (${pct}%)`;
        const bar = document.getElementById('armory-dur-bar');
        bar.style.width = `${pct}%`;
        bar.className = pct <= 0 ? 'h-full bg-rose-600' : (pct <= 35 ? 'h-full bg-amber-500' : 'h-full bg-gradient-to-r from-amber-500 to-emerald-400');
      } else {
        document.getElementById('armory-dur-text').textContent = '未裝備';
        document.getElementById('armory-dur-bar').style.width = '0%';
      }

      const ar = stats.armor;
      if (ar) {
        const arPct = Math.round((ar.durability / ar.maxDurability) * 100);
        document.getElementById('armory-armor-dur-text').textContent = `${ar.durability}/${ar.maxDurability} (${arPct}%)`;
        const arBar = document.getElementById('armory-armor-dur-bar');
        arBar.style.width = `${arPct}%`;
        arBar.className = arPct <= 0 ? 'h-full bg-rose-600' : (arPct <= 35 ? 'h-full bg-amber-500' : 'h-full bg-gradient-to-r from-sky-500 to-cyan-300');
      } else {
        document.getElementById('armory-armor-dur-text').textContent = '未裝備';
        document.getElementById('armory-armor-dur-bar').style.width = '0%';
      }

      const slotWatermarks = { weapon: '🪄', offhand: '🎵', armor: '🧥', relic: '🔮' };
      ['weapon', 'offhand', 'armor', 'relic'].forEach(slotName => {
        const item = stats[slotName];
        const sqEl = document.getElementById(`sq-slot-${slotName}`);
        if (!item) {
          sqEl.className = 'equip-square-slot w-full max-w-[78px] mx-auto rounded-xl bg-slate-950/90 border-2 border-dashed border-slate-600 flex flex-col items-center justify-center cursor-pointer hover:border-amber-400';
          sqEl.innerHTML = `<span class="text-xl opacity-35">${slotWatermarks[slotName]}</span><span class="text-[11px] font-black text-slate-400 mt-0.5">+ 空置</span>`;
          sqEl.onclick = () => { gameState.bagFilter = slotName; syncBagFilterButtons(); renderBagModal(); };
        } else {
          sqEl.className = `equip-square-slot w-full max-w-[78px] mx-auto rounded-xl rarity-${item.rarity} flex flex-col items-center justify-center cursor-pointer hover:brightness-110`;
          sqEl.innerHTML = `
            <div class="absolute top-1 left-1">${getRarityBadgeHTML(item.rarity)}</div>
            <span class="text-3xl mt-1 drop-shadow">${item.icon}</span>
            ${item.level > 0 ? `<span class="absolute bottom-1 right-1 bg-slate-950/90 border border-amber-400 text-amber-300 text-[9px] font-black px-1 rounded">+${item.level}</span>` : ''}
          `;
          sqEl.onclick = () => { gameState.selectedBagItemId = item.id; renderBagModal(); };
        }
      });

      const grid = document.getElementById('bag-items-grid');
      grid.innerHTML = '';
      let ownedList = gearCatalog.filter(g => g.owned && (gameState.bagFilter === 'all' || g.slot === gameState.bagFilter));

      if (gameState.bagSortRarity) {
        const rank = { SSR: 4, SR: 3, R: 2, N: 1 };
        ownedList.sort((a, b) => (rank[b.rarity] - rank[a.rarity]) || (b.level - a.level));
      }

      if (!ownedList.some(g => g.id === gameState.selectedBagItemId) && ownedList.length > 0) {
        gameState.selectedBagItemId = ownedList[0].id;
      }

      ownedList.forEach(item => {
        const isEq = Object.values(gameState.equipped).includes(item.id);
        const isSel = gameState.selectedBagItemId === item.id;
        const tile = document.createElement('div');
        tile.draggable = true;
        tile.className = `relative aspect-square rounded-xl rarity-${item.rarity} flex flex-col items-center justify-center p-1 cursor-pointer transition ${isSel ? 'ring-2 ring-cyan-300 scale-105 z-10' : 'opacity-90 hover:opacity-100'}`;
        tile.innerHTML = `
          <div class="absolute top-1 left-1">${getRarityBadgeHTML(item.rarity)}</div>
          ${isEq ? `<span class="absolute top-1 right-1 bg-emerald-500 text-slate-950 text-[8px] font-black px-1 rounded shadow">已裝備</span>` : ''}
          <span class="text-2xl sm:text-3xl mt-1 pointer-events-none">${item.icon}</span>
          <span class="text-[9px] font-bold text-slate-200 truncate w-full text-center px-0.5 mt-0.5 pointer-events-none">${item.name}</span>
          ${item.level > 0 ? `<span class="absolute bottom-4 right-1 bg-slate-950/90 border border-amber-400 text-amber-300 text-[8px] font-black px-1 rounded">+${item.level}</span>` : ''}
        `;
        tile.addEventListener('click', () => { gameState.selectedBagItemId = item.id; renderBagModal(); });
        tile.addEventListener('dragstart', e => { e.dataTransfer.setData('text/plain', item.id); gameState.selectedBagItemId = item.id; });
        grid.appendChild(tile);
      });

      const inspector = document.getElementById('armory-inspector-card');
      const selItem = gearCatalog.find(g => g.id === gameState.selectedBagItemId) || ownedList[0];
      if (!selItem) {
        inspector.innerHTML = `<div class="text-xs text-slate-400 text-center py-4">暫無此分類裝備，可前往鍛造爐重鑄！</div>`;
        return;
      }

      const selStats = getItemStats(selItem);
      const isCurrentlyEquipped = Object.values(gameState.equipped).includes(selItem.id);
      const currentSlotItem = stats[selItem.slot];
      const curSlotStats = getItemStats(currentSlotItem);

      const diffAtk = selStats.atk - curSlotStats.atk;
      const diffDef = selStats.def - curSlotStats.def;
      const diffMp  = selStats.mpBonus - curSlotStats.mpBonus;
      const setTagHtml = selItem.setId && gearSetsData[selItem.setId]
        ? `<span class="px-1.5 py-0.2 rounded bg-purple-950 border border-purple-500/60 text-purple-200 text-[10px] font-bold">✦ ${gearSetsData[selItem.setId].name}</span>`
        : '';

      const formatDiff = (val) => {
        if (isCurrentlyEquipped || val === 0) return '';
        return val > 0 ? `<span class="text-emerald-400 font-black ml-1">▲+${val}</span>` : `<span class="text-rose-400 font-black ml-1">▼${val}</span>`;
      };

      inspector.innerHTML = `
        <div class="flex items-start justify-between gap-2">
          <div class="flex items-center gap-2.5">
            <div class="w-12 h-12 rounded-xl rarity-${selItem.rarity} flex items-center justify-center text-3xl shrink-0">
              ${selItem.icon}
            </div>
            <div>
              <div class="flex flex-wrap items-center gap-1.5">
                ${getRarityBadgeHTML(selItem.rarity)}
                <span class="px-1.5 py-0.2 rounded bg-slate-800 text-cyan-300 text-[10px] font-bold">${getSlotChineseName(selItem.slot)}</span>
                ${setTagHtml}
                <span class="font-black text-sm text-amber-200">${selItem.name} ${selItem.level > 0 ? `+${selItem.level}` : ''}</span>
              </div>
              <div class="text-[11px] text-slate-400 mt-0.5">${selItem.desc}</div>
            </div>
          </div>
        </div>

        <div class="grid grid-cols-3 gap-1.5 bg-slate-950/90 p-2 rounded-lg border border-slate-800 text-[11px]">
          <div><span class="text-slate-400">魔攻：</span><b class="text-rose-300">+${selStats.atk}</b>${formatDiff(diffAtk)}</div>
          <div><span class="text-slate-400">護甲：</span><b class="text-sky-300">+${selStats.def}</b>${formatDiff(diffDef)}</div>
          <div><span class="text-slate-400">魔導：</span><b class="text-cyan-300">+${selStats.mpBonus}</b>${formatDiff(diffMp)}</div>
        </div>

        <div class="flex gap-2">
          <button onclick="toggleEquipItem('${selItem.id}')" class="flex-1 py-2 rounded-xl font-black text-xs transition ${isCurrentlyEquipped ? 'bg-slate-800 hover:bg-slate-700 text-amber-300 border border-amber-500/50' : 'btn-arcane-gold'}">
            ${isCurrentlyEquipped ? '卸下此裝備' : '⚔️ 穿戴裝備'}
          </button>
          <button onclick="openForgeForItem()" class="px-3.5 py-2 rounded-xl btn-arcane-dark font-bold text-xs text-amber-200">
            ⚒️ 強化 / 修復
          </button>
        </div>
      `;
    }

    function syncBagFilterButtons() {
      document.querySelectorAll('.bag-filter-btn').forEach(b => {
        b.className = b.dataset.filter === gameState.bagFilter
          ? 'bag-filter-btn px-2.5 py-1 rounded-lg text-xs font-black bg-amber-500 text-slate-950'
          : 'bag-filter-btn px-2.5 py-1 rounded-lg text-xs font-bold text-slate-300';
      });
    }

    document.querySelectorAll('.bag-filter-btn').forEach(btn => {
      btn.addEventListener('click', () => { gameState.bagFilter = btn.dataset.filter; syncBagFilterButtons(); renderBagModal(); });
    });

    document.getElementById('btn-sort-rarity').addEventListener('click', () => {
      gameState.bagSortRarity = !gameState.bagSortRarity;
      document.getElementById('btn-sort-rarity').textContent = gameState.bagSortRarity ? '✓ 已按稀有度排序' : '⇅ 按稀有度排序';
      renderBagModal();
    });

    window.toggleEquipItem = function(id) {
      const item = gearCatalog.find(g => g.id === id);
      if (!item) return;
      const key = `${item.slot}Id`;
      gameState.equipped[key] = gameState.equipped[key] === id ? null : id;
      sound.playForgeSFX();
      updateHUD();
      renderBagModal();
    };

    window.openForgeForItem = function() {
      bagModal.classList.add('hidden');
      renderForgeModal();
      forgeModal.classList.remove('hidden');
    };

    document.getElementById('btn-open-bag').addEventListener('click', () => { renderBagModal(); bagModal.classList.remove('hidden'); });
    document.getElementById('hud-durability-box').addEventListener('click', () => { renderBagModal(); bagModal.classList.remove('hidden'); });
    document.getElementById('btn-close-bag').addEventListener('click', () => bagModal.classList.add('hidden'));
    document.getElementById('btn-armory-to-forge').addEventListener('click', () => { bagModal.classList.add('hidden'); renderForgeModal(); forgeModal.classList.remove('hidden'); });

    /**
     * ============================================================================
     * 5. NPC DIALOGUE, HUD UPDATES, ABYSS & TITLES, WORLD MAP, BABEL, SKILLS, FORGE
     * ============================================================================
     */
    const npcDialogueModal = document.getElementById('npc-dialogue-modal');

    function openNPCDialogue(npc) {
      if (npc.type === 'babel') { renderBabelModal(); babelModal.classList.remove('hidden'); return; }
      if (npc.type === 'worldmap') { renderWorldMapModal(); worldmapModal.classList.remove('hidden'); return; }

      sound.init();
      document.getElementById('npc-dlg-avatar').textContent = npc.avatar || '🧙‍♂️';
      document.getElementById('npc-dlg-role').textContent = npc.role || 'Arcane Citizen';
      document.getElementById('npc-dlg-name').textContent = npc.name;
      document.getElementById('npc-dlg-text').textContent = npc.dialogue;

      const actionsEl = document.getElementById('npc-dlg-actions');
      actionsEl.innerHTML = '';

      const actBtn = document.createElement('button');
      actBtn.className = 'px-4 py-2 rounded-xl btn-arcane-gold font-black text-xs sm:text-sm';
      actBtn.textContent = npc.actionLabel || '開始試煉';
      actBtn.addEventListener('click', () => {
        npcDialogueModal.classList.add('hidden');
        if (npc.actionType === 'forge') { renderForgeModal(); forgeModal.classList.remove('hidden'); }
        else if (npc.actionType === 'gather') { openGatherMinigame(); }
        else if (npc.actionType === 'familiars') { renderFamiliarsModal(); familiarsModal.classList.remove('hidden'); }
        else if (npc.actionType === 'sightread') { startSightReadTrial(npc); }
        else if (npc.actionType === 'trial_chromatic') { startMentorTrial(npc, 'chromatic'); }
        else if (npc.actionType === 'trial_intervals') { startMentorTrial(npc, 'intervals'); }
        else { startMentorTrial(npc, 'white'); }
      });

      const closeBtn = document.createElement('button');
      closeBtn.className = 'px-4 py-2 rounded-xl btn-arcane-dark font-bold text-xs sm:text-sm';
      closeBtn.textContent = '稍後再說';
      closeBtn.addEventListener('click', () => npcDialogueModal.classList.add('hidden'));

      actionsEl.appendChild(closeBtn);
      actionsEl.appendChild(actBtn);
      npcDialogueModal.classList.remove('hidden');
    }

    document.getElementById('btn-close-npc-dlg').addEventListener('click', () => npcDialogueModal.classList.add('hidden'));

    function showToast(msg, borderClass = 'border-amber-400 text-amber-100') {
      const container = document.getElementById('toast-container');
      const el = document.createElement('div');
      el.className = `arcane-glass ${borderClass} px-4 py-2 rounded-xl font-bold text-xs sm:text-sm text-center animate-pop`;
      el.textContent = msg;
      container.appendChild(el);
      setTimeout(() => {
        el.style.opacity = '0';
        el.style.transition = 'opacity 0.3s ease';
        setTimeout(() => el.remove(), 300);
      }, 3000);
    }

    function renderUltimatesHUD() {
      const bar = document.getElementById('ultimates-bar');
      bar.innerHTML = '';
      musicUltimates.forEach(u => {
        const canCast = gameState.mana >= u.cost;
        const btn = document.createElement('button');
        btn.disabled = !canCast;
        btn.className = canCast
          ? `flex items-center gap-1.5 px-2.5 py-1.5 rounded-xl bg-gradient-to-b ${u.btnGrad} border text-amber-50 shadow-lg cursor-pointer active:scale-95 transition animate-arcane-glow`
          : `flex items-center gap-1.5 px-2.5 py-1.5 rounded-xl bg-slate-950/85 border border-slate-800 text-slate-600 cursor-not-allowed`;
        btn.innerHTML = `
          <span class="text-sm">${u.icon}</span>
          <div class="text-left leading-tight">
            <div class="text-[10px] font-black">${u.name}</div>
            <div class="text-[9px] font-bold ${canCast ? 'text-cyan-300' : 'text-slate-600'}">${u.cost}MP [${u.key}]</div>
          </div>
        `;
        btn.addEventListener('click', () => triggerUltimate(u.id));
        bar.appendChild(btn);
      });
    }

    function updateHUD() {
      const stats = getPlayerTotalStats();
      gameState.mana = Math.min(stats.maxMana, gameState.mana);
      gameState.hp = Math.min(stats.effectiveMaxHp, gameState.hp);

      const tObj = getActiveTitle();
      document.getElementById('hud-active-title').textContent = `✦ ${tObj.name}`;

      document.getElementById('ui-hp-bar').style.width = `${Math.max(0, Math.round((gameState.hp / stats.effectiveMaxHp) * 100))}%`;
      document.getElementById('ui-hp-text').textContent = `${gameState.hp}/${stats.effectiveMaxHp}`;

      const barEl = document.getElementById('ui-barrier-text');
      if (gameState.barrier > 0) {
        barEl.textContent = `+${gameState.barrier}盾`;
        barEl.classList.remove('hidden');
      } else {
        barEl.classList.add('hidden');
      }

      document.getElementById('ui-mana-bar').style.width = `${Math.min(100, Math.round((gameState.mana / stats.maxMana) * 100))}%`;
      document.getElementById('ui-mana-text').textContent = `${gameState.mana}/${stats.maxMana}`;

      document.getElementById('ui-level').textContent = `Lv.${gameState.level}`;
      const spBadge = document.getElementById('ui-sp-badge');
      const spAlert = document.getElementById('badge-sp-alert');
      if (gameState.sp > 0) {
        spBadge.textContent = `✦ SP ${gameState.sp}`;
        spBadge.classList.remove('hidden');
        spAlert.classList.remove('hidden');
      } else {
        spBadge.classList.add('hidden');
        spAlert.classList.add('hidden');
      }

      document.getElementById('ui-atk-badge').textContent = `🪄 魔攻 ${stats.totalAtk}${stats.weaponBroken ? '(損)' : ''}`;
      document.getElementById('ui-def-badge').textContent = `🛡️ 護甲 ${stats.totalDef}`;

      const f1 = familiarsList.find(f => f.id === gameState.activeFamiliars[0]);
      const f2 = familiarsList.find(f => f.id === gameState.activeFamiliars[1]);
      document.getElementById('hud-familiar-badge').textContent = `${f1 ? f1.icon : ''}${f2 ? f2.icon : ''}` || '✦';
      if (f1) {
        familiarOrb1.children[0].material.color.setHex(f1.orbColor);
        const s1 = 1 + ((f1.starLevel || 1) - 1) * 0.25;
        familiarOrb1.scale.set(s1, s1, s1);
        familiarOrb1.children[1].visible = (f1.starLevel || 1) >= 2;
      }
      familiarOrb1.visible = !!f1;
      if (f2) {
        familiarOrb2.children[0].material.color.setHex(f2.orbColor);
        const s2 = 1 + ((f2.starLevel || 1) - 1) * 0.25;
        familiarOrb2.scale.set(s2, s2, s2);
        familiarOrb2.children[1].visible = (f2.starLevel || 1) >= 2;
      }
      familiarOrb2.visible = !!f2;

      const w = stats.weapon;
      const ar = stats.armor;
      const durBar = document.getElementById('ui-dur-bar');
      const durText = document.getElementById('ui-dur-text');
      const repAlert = document.getElementById('badge-repair-alert');
      const armorLow = ar && (ar.durability / ar.maxDurability) <= 0.35;

      if (w) {
        document.getElementById('hud-weapon-icon').textContent = w.icon;
        const pct = Math.round((w.durability / w.maxDurability) * 100);
        durBar.style.width = `${pct}%`;
        durText.textContent = `${w.durability}/${w.maxDurability}`;
        durBar.className = pct <= 0 ? 'h-full bg-rose-600' : (pct <= 35 ? 'h-full bg-amber-500' : 'h-full bg-emerald-400');
        if (pct <= 35 || armorLow) repAlert.classList.remove('hidden'); else repAlert.classList.add('hidden');
      } else {
        document.getElementById('hud-weapon-icon').textContent = '✊';
        durBar.style.width = '0%';
        durText.textContent = '空手';
        if (armorLow) repAlert.classList.remove('hidden'); else repAlert.classList.add('hidden');
      }

      renderUltimatesHUD();
      saveGameProgress();
    }

    function addMana(amt) { gameState.mana = Math.min(getPlayerTotalStats().maxMana, gameState.mana + amt); updateHUD(); }
    function healPlayer(amt) { gameState.hp = Math.min(getPlayerTotalStats().effectiveMaxHp, gameState.hp + amt); updateHUD(); }
    function addExp(amt) {
      gameState.exp += amt;
      const req = gameState.level * 110;
      if (gameState.exp >= req) {
        gameState.exp -= req;
        gameState.level += 1;
        gameState.sp += 1;
        gameState.maxHp += 25;
        gameState.hp = getPlayerTotalStats().effectiveMaxHp;
        showToast(`🌟 魔導階位提升至 Lv.${gameState.level}！獲得 +1 天賦點 (SP)！`);
      }
      updateHUD();
    }

    // --- ENDLESS ABYSS & TITLES MODAL ---
    const abyssModal = document.getElementById('abyss-modal');
    function renderAbyssModal() {
      const nextFloor = gameState.abyssBestFloor + 1;
      document.getElementById('abyss-best-floor').textContent = gameState.abyssBestFloor;
      document.getElementById('abyss-next-floor').textContent = nextFloor;
      document.getElementById('abyss-btn-floor').textContent = nextFloor;

      const grid = document.getElementById('abyss-titles-grid');
      grid.innerHTML = '';
      abyssTitlesData.forEach(t => {
        const unlocked = gameState.abyssBestFloor >= t.reqFloor;
        const equipped = gameState.activeTitleId === t.id;
        const card = document.createElement('div');
        card.className = `arcane-subpanel rounded-xl p-3 border flex items-center justify-between gap-2 ${equipped ? 'border-amber-400 bg-slate-900' : 'border-slate-800'}`;
        card.innerHTML = `
          <div>
            <div class="font-epic font-black text-xs sm:text-sm ${unlocked ? 'text-amber-300' : 'text-slate-500'}">🎖️ ${t.name}</div>
            <div class="text-[11px] text-cyan-300 mt-0.5">${t.bonusText}</div>
            <div class="text-[10px] text-slate-400 mt-0.5">${unlocked ? '✓ 已解鎖榮耀稱號' : `🔒 通關深淵第 ${t.reqFloor} 層解鎖`}</div>
          </div>
          ${unlocked
            ? `<button onclick="equipAbyssTitle('${t.id}')" class="px-3 py-1.5 rounded-lg text-xs font-black shrink-0 ${equipped ? 'bg-slate-800 text-amber-300 border border-amber-500/50' : 'btn-arcane-gold'}">${equipped ? '✦ 佩戴中' : '佩戴'}</button>`
            : `<span class="text-xs text-slate-600 shrink-0">未解鎖</span>`}
        `;
        grid.appendChild(card);
      });
    }

    window.equipAbyssTitle = function(titleId) {
      gameState.activeTitleId = titleId;
      sound.playSuccessSFX();
      updateHUD();
      renderAbyssModal();
      showToast(`🎖️ 已佩戴稱號【${getActiveTitle().name}】！`);
    };

    document.getElementById('btn-enter-abyss-floor').addEventListener('click', () => {
      const floor = gameState.abyssBestFloor + 1;
      abyssModal.classList.add('hidden');
      const noteLen = Math.min(6, 3 + Math.floor(floor / 3));
      const targetSeq = generateSequenceByTheory('chromatic', noteLen);
      gameState.currentChallenge = {
        mode: 'abyss', theory: 'chromatic', abyssFloor: floor,
        targetSeq, userSeq: [], instrument: floor % 2 === 0 ? 'guitar' : 'piano', solved: false
      };
      setupChallengeModalUI({
        avatar: '🌀', name: `無盡深淵 第 ${floor} 層守護靈`,
        title: `無盡音律試煉 · 連續重現 ${noteLen} 個半音階音符`,
        dialogue: `「深淵第 ${floor} 層的共鳴考驗！聆聽這段 ${noteLen} 音半音階旋律並精準彈出！」`,
        showMonsterBar: false, showStaff: false, showNormalAtkBtn: false, theory: 'chromatic'
      });
    });

    document.getElementById('btn-open-abyss').addEventListener('click', () => { renderAbyssModal(); abyssModal.classList.remove('hidden'); });
    document.getElementById('hud-active-title').addEventListener('click', () => { renderAbyssModal(); abyssModal.classList.remove('hidden'); });
    document.getElementById('btn-close-abyss').addEventListener('click', () => abyssModal.classList.add('hidden'));

    const worldmapModal = document.getElementById('worldmap-modal');
    function renderWorldMapModal() {
      const list = document.getElementById('worldmap-list');
      list.innerHTML = '';
      Object.values(biomesData).forEach(b => {
        const isCurrent = gameState.currentBiome === b.id;
        const card = document.createElement('div');
        card.className = `arcane-subpanel rounded-xl p-3.5 border flex flex-col justify-between gap-3 ${isCurrent ? 'border-amber-400 bg-slate-900' : 'border-slate-800'}`;
        card.innerHTML = `
          <div>
            <div class="font-epic font-black text-sm text-amber-300">${b.title}</div>
            <div class="text-[11px] font-bold text-cyan-300 mt-0.5">${b.subtitle}</div>
            <p class="text-xs text-slate-300 mt-2 leading-relaxed">${b.desc}</p>
          </div>
          <button onclick="travelToBiome('${b.id}')" class="w-full py-2 rounded-xl font-black text-xs transition ${isCurrent ? 'bg-slate-800 text-amber-300 border border-amber-500/50' : 'btn-arcane-gold'}">
            ${isCurrent ? '✦ 當前所在 3D 領域' : '🌀 啟動符文傳送'}
          </button>
        `;
        list.appendChild(card);
      });
    }

    window.travelToBiome = function(biomeId) {
      sound.playSuccessSFX();
      build3DBiome(biomeId, false);
      worldmapModal.classList.add('hidden');
      showToast(`🌀 已傳送至【${biomesData[biomeId].title}】！`);
    };

    document.getElementById('btn-open-worldmap').addEventListener('click', () => { renderWorldMapModal(); worldmapModal.classList.remove('hidden'); });
    document.getElementById('btn-close-worldmap').addEventListener('click', () => worldmapModal.classList.add('hidden'));

    const babelModal = document.getElementById('babel-modal');
    function renderBabelModal() {
      const list = document.getElementById('babel-floors-list');
      list.innerHTML = '';
      babelMasterpieces.forEach(item => {
        const cleared = gameState.babelCleared.includes(item.floor);
        const card = document.createElement('div');
        card.className = 'arcane-subpanel rounded-xl p-3 flex flex-col sm:flex-row sm:items-center justify-between gap-3';
        card.innerHTML = `
          <div>
            <div class="flex flex-wrap items-center gap-2">
              <span class="font-epic font-black text-sm text-amber-300">${item.title}</span>
              <span class="text-[10px] px-2 py-0.5 rounded bg-slate-950 text-slate-400 border border-slate-700">${item.composer}</span>
              ${cleared ? '<span class="text-[10px] px-2 py-0.5 rounded bg-emerald-950 text-emerald-300 border border-emerald-500 font-bold">✓ 已通關</span>' : ''}
            </div>
            <p class="text-xs text-slate-300 mt-1">${item.desc}</p>
            <div class="text-[11px] font-bold text-purple-300 mt-1">
              首通獎勵：✦ +${item.rewardSP} 天賦點 (SP) ｜ 🪨+${item.rewardMats.ore} 🪵+${item.rewardMats.wood} ✨+${item.rewardMats.string}${item.rewardMats.core ? ` 💠+${item.rewardMats.core}` : ''}
            </div>
          </div>
          <div class="flex gap-1.5 shrink-0">
            <button onclick="previewBabelSong(${item.floor})" class="px-3 py-1.5 rounded-lg btn-arcane-dark text-xs font-bold">🔊 聆聽名曲</button>
            <button onclick="startBabelTrial(${item.floor})" class="px-4 py-1.5 rounded-lg btn-arcane-gold text-xs font-black">🎹 演奏挑戰</button>
          </div>
        `;
        list.appendChild(card);
      });
    }

    window.previewBabelSong = function(floor) {
      const item = babelMasterpieces.find(b => b.floor === floor);
      if (item) sound.playSequence(item.notes, item.instrument, 0.36);
    };

    window.startBabelTrial = function(floor) {
      const item = babelMasterpieces.find(b => b.floor === floor);
      if (!item) return;
      babelModal.classList.add('hidden');
      openBabelChallenge(item);
    };

    document.getElementById('btn-open-babel').addEventListener('click', () => { renderBabelModal(); babelModal.classList.remove('hidden'); });
    document.getElementById('btn-close-babel').addEventListener('click', () => babelModal.classList.add('hidden'));

    const skillsModal = document.getElementById('skills-modal');
    function renderSkillsModal() {
      document.getElementById('skills-sp-display').textContent = gameState.sp;
      const grid = document.getElementById('skills-trees-grid');
      grid.innerHTML = '';

      skillTreesData.forEach(branch => {
        const col = document.createElement('div');
        col.className = `arcane-subpanel rounded-xl p-3 border ${branch.color} space-y-2.5`;
        col.innerHTML = `<h3 class="font-epic font-black text-sm ${branch.color.split(' ')[0]} border-b border-slate-800 pb-1.5">${branch.title}</h3>`;

        branch.nodes.forEach(node => {
          const curLv = gameState.skills[node.id] || 0;
          const isMax = curLv >= node.maxLv;
          const canLearn = !isMax && gameState.sp > 0;
          const nCard = document.createElement('div');
          nCard.className = 'bg-slate-950/90 rounded-lg p-2.5 border border-slate-800 space-y-1.5';
          nCard.innerHTML = `
            <div class="flex justify-between items-center">
              <span class="font-black text-xs text-amber-200">${node.name}</span>
              <span class="text-[10px] font-bold text-cyan-300">Lv.${curLv}/${node.maxLv}</span>
            </div>
            <p class="text-[11px] text-slate-400 leading-snug">${node.desc}</p>
            <button onclick="learnSkillNode('${node.id}', ${node.maxLv})" ${canLearn ? '' : 'disabled'} class="w-full py-1 rounded-lg text-xs font-black transition ${canLearn ? 'btn-arcane-gold cursor-pointer' : 'bg-slate-900 text-slate-600 border border-slate-800 cursor-not-allowed'}">
              ${isMax ? '★ 已達巔峰' : '✦ 消耗 1 SP 領悟'}
            </button>
          `;
          col.appendChild(nCard);
        });
        grid.appendChild(col);
      });
    }

    window.learnSkillNode = function(nodeId, maxLv) {
      if (gameState.sp <= 0 || (gameState.skills[nodeId] || 0) >= maxLv) return;
      gameState.sp -= 1;
      gameState.skills[nodeId] = (gameState.skills[nodeId] || 0) + 1;
      sound.playSuccessSFX();
      showToast('🌳 已領悟全新魔導樂派天賦！');
      updateHUD();
      renderSkillsModal();
    };

    document.getElementById('btn-open-skills').addEventListener('click', () => { renderSkillsModal(); skillsModal.classList.remove('hidden'); });
    document.getElementById('ui-sp-badge').addEventListener('click', () => { renderSkillsModal(); skillsModal.classList.remove('hidden'); });
    document.getElementById('btn-close-skills').addEventListener('click', () => skillsModal.classList.add('hidden'));

    function trigger3DShockwave(colorHex) {
      const geo = new THREE.RingGeometry(0.4, 0.85, 32);
      const mat = new THREE.MeshBasicMaterial({ color: colorHex, side: THREE.DoubleSide, transparent: true, opacity: 0.95 });
      const mesh = new THREE.Mesh(geo, mat);
      mesh.rotation.x = -Math.PI / 2;
      mesh.position.set(gameState.playerPos.x, 0.15, gameState.playerPos.z);
      scene.add(mesh);
      shockwaveMeshes.push({ mesh, scale: 1, alpha: 0.95 });
    }

    function triggerScreenShake() {
      const vp = document.getElementById('viewport-container');
      vp.classList.remove('animate-shake');
      void vp.offsetWidth;
      vp.classList.add('animate-shake');
    }

    function triggerUltimate(ultId) {
      const ult = musicUltimates.find(u => u.id === ultId);
      if (!ult || gameState.mana < ult.cost) return;

      gameState.mana -= ult.cost;
      gameState.castAnimTimer = 0.75;
      sound.playUltimateSFX(ultId, ultId === 6 ? gameState.customUltimate : null);

      const shieldLv = gameState.skills.c_symphonic_shield || 0;
      if (shieldLv > 0) gameState.barrier += shieldLv * 35;

      updateHUD();
      const stats = getPlayerTotalStats();
      const relicBonus = (stats.relic && stats.relic.id === 'golden_tuning_fork') ? 1.15 : 1.0;
      const dualBonus = (stats.weapon && stats.weapon.affinity === 'dual') ? 1.25 : 1.0;
      const astralSetBonus = (stats.setCounts && stats.setCounts.astral >= 4) ? 1.25 : 1.0;

      const inBattle = gameState.currentChallenge && gameState.currentChallenge.mode === 'monster' && !gameState.currentChallenge.solved;
      const battleMonster = inBattle ? gameState.currentChallenge.entity : null;

      const applyUltimateDamage = (baseDmg, stunRounds = 0) => {
        const finalDmg = Math.round(baseDmg * relicBonus * dualBonus * astralSetBonus);
        if (battleMonster) {
          let actualDmg = finalDmg;
          if (battleMonster.shield > 0) {
            battleMonster.shield = Math.max(0, battleMonster.shield - 1);
            actualDmg = Math.round(finalDmg * 0.65);
            if (battleMonster.enraged && battleMonster.shield === 0) {
              battleMonster.enraged = false;
              battleMonster.enrageCountdown = 0;
              showToast('⚡ 奧義擊碎狂暴護盾，成功打斷大魔王終焉詠唱！', 'border-cyan-400 text-cyan-200');
            }
          }
          battleMonster.hp -= actualDmg;
          checkBossPhase2Enrage(battleMonster);
          if (stunRounds > 0) battleMonster.stunned = stunRounds;
          updateMonsterCombatBar(battleMonster);
          renderBattleUltimates();
          if (battleMonster.hp <= 0) {
            completeMonsterVictory(battleMonster, actualDmg, true);
          } else {
            const fb = document.getElementById('modal-feedback');
            fb.className = 'rounded-xl p-2 text-center font-bold text-xs sm:text-sm bg-amber-950/90 text-amber-200 border border-amber-500 animate-pop';
            fb.textContent = `✦ 魔導奧義【${ult.name}】轟擊！造成 ${actualDmg} 點共鳴傷害！`;
            fb.classList.remove('hidden');
          }
        } else {
          let defeated = 0;
          (biomeMonstersMap[gameState.currentBiome] || []).forEach(m => {
            if (m.respawnTimer <= 0 && Math.hypot(m.x - gameState.playerPos.x, m.z - gameState.playerPos.z) <= 13) {
              m.hp -= finalDmg;
              spawnFloating3DDamage(m.x, 2.5, m.z, `-${finalDmg} 奧義`, true);
              if (m.hp <= 0) {
                m.respawnTimer = m.isBoss ? 30 : 15;
                m.hp = m.maxHp;
                defeated++;
                addExp(m.rewardExp);
                Object.keys(m.rewardMats).forEach(k => gameState.materials[k] += m.rewardMats[k]);
              }
            }
          });
          if (defeated > 0) {
            build3DBiome(gameState.currentBiome, true);
            showToast(`🪄 3D 魔導奧義【${ult.name}】淨化了附近 ${defeated} 名游蕩魔物！`);
          }
        }
      };

      if (ultId === 1) { trigger3DShockwave(0x22d3ee); showToast(`🌊 詠唱【音波震盪波】！`); applyUltimateDamage(stats.totalAtk * 2.0 + 25, 1); }
      else if (ultId === 2) { const healAmt = 75 + gameState.level * 12; healPlayer(healAmt); trigger3DShockwave(0x34d399); showToast(`💚 詠唱【聖詠治癒和弦】！恢復 ${healAmt} HP！`); if (inBattle) renderBattleUltimates(); }
      else if (ultId === 3) { triggerScreenShake(); trigger3DShockwave(0x818cf8); showToast(`🌠 詠唱【鋼琴星隕協奏】！`); applyUltimateDamage(stats.totalAtk * 2.7 + 45, 0); }
      else if (ultId === 4) { triggerScreenShake(); trigger3DShockwave(0xf59e0b); showToast(`⚡ 詠唱【狂雷電結他獨奏】！`); applyUltimateDamage(stats.totalAtk * 3.1 + 50, 0); }
      else if (ultId === 5) {
        triggerScreenShake(); trigger3DShockwave(0xf43f5e);
        const w = getEquippedWeapon();
        if (w) { w.durability = Math.min(w.maxDurability, w.durability + 15); updateHUD(); }
        showToast(`🔥 終焉奧義【終焉交響風暴】！！`);
        applyUltimateDamage(stats.totalAtk * 4.3 + 90, 1);
      } else if (ultId === 6) {
        const uniqueNotes = new Set(gameState.customUltimate.notes).size;
        const mult = 1.0 + uniqueNotes * 0.08;
        triggerScreenShake(); trigger3DShockwave(0xc084fc);
        showToast(`🎼 奏響自創奧義【靈魂協奏曲】(${mult.toFixed(2)}x)！！`);
        applyUltimateDamage((stats.totalAtk * 3.6 + 70) * mult, 1);
      }
    }

    function renderForgeModal() {
      document.getElementById('forge-mat-ore').textContent = gameState.materials.ore;
      document.getElementById('forge-mat-wood').textContent = gameState.materials.wood;
      document.getElementById('forge-mat-string').textContent = gameState.materials.string;
      document.getElementById('forge-mat-thunder').textContent = gameState.materials.thunder;
      document.getElementById('forge-mat-core').textContent = gameState.materials.core;

      const list = document.getElementById('forge-list');
      list.innerHTML = '';
      gearCatalog.forEach(item => {
        const card = document.createElement('div');
        card.className = 'arcane-subpanel rounded-xl p-3 flex flex-col sm:flex-row sm:items-center justify-between gap-2.5';
        if (!item.owned && item.craftCost) {
          const c = item.craftCost;
          const can = gameState.materials.ore >= c.ore && gameState.materials.wood >= c.wood && gameState.materials.string >= c.string && gameState.materials.thunder >= (c.thunder || 0) && gameState.materials.core >= (c.core || 0);
          card.innerHTML = `
            <div class="flex items-start gap-2.5">
              <span class="text-2xl">${item.icon}</span>
              <div>
                <div class="flex items-center gap-1.5">
                  ${getRarityBadgeHTML(item.rarity)}
                  <span class="text-[10px] text-cyan-300 font-bold">[${getSlotChineseName(item.slot)}]</span>
                  <span class="font-black text-xs text-amber-200">${item.name}</span>
                </div>
                <div class="text-[10px] text-slate-300">魔攻+${item.baseAtk} 護甲+${item.baseDef} MP+${item.mpBonus} — ${item.desc}</div>
                <div class="text-[10px] font-bold text-amber-300 mt-0.5">素材：🪨${c.ore} 🪵${c.wood} ✨${c.string}${c.thunder ? ` ⚡${c.thunder}` : ''}${c.core ? ` 💠${c.core}` : ''}</div>
              </div>
            </div>
            <button onclick="craftGear('${item.id}')" ${can ? '' : 'disabled'} class="px-3.5 py-1.5 rounded-lg font-black text-xs shrink-0 ${can ? 'btn-arcane-gold' : 'bg-slate-900 text-slate-600'}">⚒️ 鍛造</button>
          `;
        } else {
          const s = getItemStats(item);
          const hasDur = item.slot === 'weapon' || item.slot === 'armor';
          const canRep = hasDur && item.durability < item.maxDurability && gameState.materials.ore >= 1 && gameState.materials.wood >= 1;
          const upg = { ore: 2 + item.level * 2, wood: 2 + item.level, string: 1 + Math.floor(item.level / 2) };
          const canUpg = item.level < 5 && gameState.materials.ore >= upg.ore && gameState.materials.wood >= upg.wood && gameState.materials.string >= upg.string;
          card.innerHTML = `
            <div class="flex items-start gap-2.5">
              <span class="text-2xl">${item.icon}</span>
              <div>
                <div class="flex items-center gap-1.5">
                  ${getRarityBadgeHTML(item.rarity)}
                  <span class="text-[10px] text-cyan-300 font-bold">[${getSlotChineseName(item.slot)}]</span>
                  <span class="font-black text-xs text-amber-200">${item.name} +${item.level}</span>
                </div>
                <div class="text-[10px] text-slate-300">魔攻+${s.rawAtk} 護甲+${s.rawDef} MP+${s.mpBonus} ${hasDur ? `｜ 耐久 ${item.durability}/${item.maxDurability}` : ''}</div>
              </div>
            </div>
            <div class="flex gap-1.5 shrink-0">
              ${hasDur ? `<button onclick="repairGear('${item.id}')" ${canRep ? '' : 'disabled'} class="px-2.5 py-1 rounded-lg text-xs font-bold ${canRep ? 'bg-emerald-800 text-emerald-100' : 'bg-slate-900 text-slate-600'}">🔧 修復(🪨1🪵1)</button>` : ''}
              <button onclick="upgradeGear('${item.id}')" ${canUpg ? '' : 'disabled'} class="px-2.5 py-1 rounded-lg text-xs font-black ${canUpg ? 'btn-arcane-gold' : 'bg-slate-900 text-slate-600'}">${item.level >= 5 ? 'MAX' : `⬆️ +${item.level + 1} (🪨${upg.ore}🪵${upg.wood}✨${upg.string})`}</button>
            </div>
          `;
        }
        list.appendChild(card);
      });
    }

    window.repairGear = function(id) {
      const it = gearCatalog.find(g => g.id === id);
      if (!it || gameState.materials.ore < 1 || gameState.materials.wood < 1) return;
      gameState.materials.ore--; gameState.materials.wood--;
      it.durability = it.maxDurability;
      sound.playForgeSFX(); updateHUD(); renderForgeModal();
    };
    window.upgradeGear = function(id) {
      const it = gearCatalog.find(g => g.id === id);
      const upg = { ore: 2 + it.level * 2, wood: 2 + it.level, string: 1 + Math.floor(it.level / 2) };
      if (!it || it.level >= 5 || gameState.materials.ore < upg.ore || gameState.materials.wood < upg.wood || gameState.materials.string < upg.string) return;
      gameState.materials.ore -= upg.ore; gameState.materials.wood -= upg.wood; gameState.materials.string -= upg.string;
      it.level++; it.maxDurability += 15; it.durability = it.maxDurability;
      sound.playForgeSFX(); updateHUD(); renderForgeModal();
    };
    window.craftGear = function(id) {
      const it = gearCatalog.find(g => g.id === id);
      if (!it || it.owned) return;
      const c = it.craftCost;
      if (gameState.materials.ore < c.ore || gameState.materials.wood < c.wood || gameState.materials.string < c.string || gameState.materials.thunder < (c.thunder || 0) || gameState.materials.core < (c.core || 0)) return;
      gameState.materials.ore -= c.ore; gameState.materials.wood -= c.wood; gameState.materials.string -= c.string; gameState.materials.thunder -= (c.thunder || 0); gameState.materials.core -= (c.core || 0);
      it.owned = true; gameState.equipped[`${it.slot}Id`] = it.id; gameState.selectedBagItemId = it.id;
      sound.playForgeSFX(); showToast(`🎉 成功鍛造並裝備 [${it.rarity}]【${it.name}】！`); updateHUD(); renderForgeModal();
    };

    document.getElementById('btn-open-forge').addEventListener('click', () => { renderForgeModal(); forgeModal.classList.remove('hidden'); });
    document.getElementById('btn-close-forge').addEventListener('click', () => forgeModal.classList.add('hidden'));
    document.getElementById('btn-forge-to-gather').addEventListener('click', () => { forgeModal.classList.add('hidden'); openGatherMinigame(); });

    // --- FAMILIAR STAR UPGRADE SYSTEM ---
    const familiarsModal = document.getElementById('familiars-modal');
    function renderFamiliarsModal() {
      const maxSlots = (gameState.skills.c_dual_familiar || 0) >= 1 ? 2 : 1;
      document.getElementById('familiars-slot-hint').textContent = `可召喚 ${maxSlots} 隻樂靈隨行（已召喚 ${gameState.activeFamiliars.length}/${maxSlots}）｜ 餵食素材可升星覺醒採集自動接音！`;
      const list = document.getElementById('familiars-list');
      list.innerHTML = '';
      familiarsList.forEach(fam => {
        const isActive = gameState.activeFamiliars.includes(fam.id);
        const stars = fam.starLevel || 1;
        const starIcons = '★'.repeat(stars) + '☆'.repeat(3 - stars);
        const upgCost = { ore: stars * 3, wood: stars * 3, string: stars * 2 };
        const canStarUp = fam.unlocked && stars < 3 && gameState.materials.ore >= upgCost.ore && gameState.materials.wood >= upgCost.wood && gameState.materials.string >= upgCost.string;

        const card = document.createElement('div');
        card.className = `arcane-subpanel rounded-xl p-3 border flex flex-col sm:flex-row sm:items-center justify-between gap-3 ${isActive ? 'border-amber-400 bg-slate-900' : 'border-slate-800'}`;
        card.innerHTML = `
          <div class="flex items-start gap-2.5">
            <span class="text-3xl">${fam.icon}</span>
            <div>
              <div class="flex flex-wrap items-center gap-2">
                <span class="font-epic font-black text-sm text-amber-200">${fam.name}</span>
                <span class="text-xs font-black text-yellow-300 tracking-widest">${starIcons}</span>
                <span class="text-[10px] text-cyan-300">[${fam.role}]</span>
              </div>
              <p class="text-xs text-slate-300 mt-0.5">${fam.desc}</p>
              <div class="text-[10px] text-emerald-300 font-bold mt-0.5">
                當前星級效果：戰鬥被動 ${(100 + (stars - 1) * 35)}% 效能 ${stars >= 2 ? `｜ 採集模式每 ${stars === 3 ? '5' : '9'} 秒自動接住漏掉音符！` : '（升至 2★ 解鎖採集自動接音）'}
              </div>
              ${!fam.unlocked ? `<div class="text-[10px] text-rose-400 mt-1">🔒 ${fam.unlockCondition}</div>` : ''}
            </div>
          </div>
          ${fam.unlocked
            ? `<div class="flex sm:flex-col gap-1.5 shrink-0">
                <button onclick="toggleFamiliar('${fam.id}')" class="px-3.5 py-1.5 rounded-lg text-xs font-black ${isActive ? 'bg-slate-800 text-amber-300 border border-amber-500/50' : 'btn-arcane-gold'}">${isActive ? '✦ 隨行中' : '召喚'}</button>
                ${stars < 3
                  ? `<button onclick="upgradeFamiliarStar('${fam.id}')" ${canStarUp ? '' : 'disabled'} class="px-3 py-1 rounded-lg text-[10px] font-black ${canStarUp ? 'bg-purple-700 hover:bg-purple-600 text-white border border-purple-300' : 'bg-slate-900 text-slate-600'}">⬆️ 升至 ${stars + 1}★ (🪨${upgCost.ore}🪵${upgCost.wood}✨${upgCost.string})</button>`
                  : `<span class="text-center text-[10px] font-black text-amber-300">👑 已滿星覺醒</span>`}
              </div>`
            : `<span class="text-xs text-slate-600 shrink-0">未解鎖</span>`}
        `;
        list.appendChild(card);
      });
    }

    window.upgradeFamiliarStar = function(id) {
      const fam = familiarsList.find(f => f.id === id);
      if (!fam || !fam.unlocked || (fam.starLevel || 1) >= 3) return;
      const stars = fam.starLevel || 1;
      const upgCost = { ore: stars * 3, wood: stars * 3, string: stars * 2 };
      if (gameState.materials.ore < upgCost.ore || gameState.materials.wood < upgCost.wood || gameState.materials.string < upgCost.string) return;
      gameState.materials.ore -= upgCost.ore;
      gameState.materials.wood -= upgCost.wood;
      gameState.materials.string -= upgCost.string;
      fam.starLevel = stars + 1;
      sound.playForgeSFX();
      showToast(`🌟【${fam.name}】進化至 ${fam.starLevel}★！已覺醒節奏採集自動接音光環！`);
      updateHUD();
      renderFamiliarsModal();
    };

    window.toggleFamiliar = function(id) {
      const maxSlots = (gameState.skills.c_dual_familiar || 0) >= 1 ? 2 : 1;
      if (gameState.activeFamiliars.includes(id)) {
        gameState.activeFamiliars = gameState.activeFamiliars.filter(f => f !== id);
      } else {
        if (gameState.activeFamiliars.length >= maxSlots) gameState.activeFamiliars.shift();
        gameState.activeFamiliars.push(id);
      }
      sound.playSuccessSFX();
      updateHUD();
      renderFamiliarsModal();
    };

    document.getElementById('btn-open-familiars').addEventListener('click', () => { renderFamiliarsModal(); familiarsModal.classList.remove('hidden'); });
    document.getElementById('btn-close-familiars').addEventListener('click', () => familiarsModal.classList.add('hidden'));

    const composerModal = document.getElementById('composer-modal');
    function encodeResonanceShareCode() {
      const prefix = gameState.customUltimate.instrument === 'piano' ? 'RES-PNO-' : 'RES-GTR-';
      return prefix + gameState.customUltimate.notes.join('-');
    }

    function renderComposerGrid() {
      const grid = document.getElementById('composer-grid');
      grid.innerHTML = '';
      [...sound.whiteNotes].reverse().forEach(note => {
        const row = document.createElement('div');
        row.className = 'grid grid-cols-9 gap-1 items-center';
        row.innerHTML = `<div class="text-[11px] font-black text-amber-300 text-right pr-2">${note.solfege}</div>`;
        for (let step = 0; step < 8; step++) {
          const isSel = gameState.customUltimate.notes[step] === note.id;
          const cell = document.createElement('button');
          cell.className = isSel
            ? 'h-6 rounded bg-amber-400 text-slate-950 font-black text-[10px]'
            : 'h-6 rounded bg-slate-950 hover:bg-slate-800 border border-slate-800 text-slate-600 text-[10px]';
          cell.textContent = isSel ? note.solfege : `拍${step + 1}`;
          cell.addEventListener('click', () => {
            gameState.customUltimate.notes[step] = note.id;
            sound.playNote(note.freq, gameState.customUltimate.instrument, 0.45);
            renderComposerGrid();
          });
          row.appendChild(cell);
        }
        grid.appendChild(row);
      });
      const uniqueCount = new Set(gameState.customUltimate.notes).size;
      document.getElementById('composer-power-preview').textContent = `預計奧義威力加成：${(1.0 + uniqueCount * 0.08).toFixed(2)}x（${uniqueCount} 種不同音階）`;
      document.getElementById('comp-share-code').value = encodeResonanceShareCode();
    }

    document.getElementById('comp-inst-piano').addEventListener('click', () => { gameState.customUltimate.instrument = 'piano'; renderComposerGrid(); });
    document.getElementById('comp-inst-guitar').addEventListener('click', () => { gameState.customUltimate.instrument = 'guitar'; renderComposerGrid(); });
    document.getElementById('btn-comp-random').addEventListener('click', () => {
      gameState.customUltimate.notes = Array.from({ length: 8 }, () => sound.whiteNotes[Math.floor(Math.random() * sound.whiteNotes.length)].id);
      renderComposerGrid();
      sound.playSequence(gameState.customUltimate.notes, gameState.customUltimate.instrument, 0.22);
    });
    document.getElementById('btn-comp-preview').addEventListener('click', () => sound.playSequence(gameState.customUltimate.notes, gameState.customUltimate.instrument, 0.24));
    document.getElementById('btn-comp-copy').addEventListener('click', () => {
      const inp = document.getElementById('comp-share-code');
      inp.select(); document.execCommand('copy');
      showToast('📋 已複製【共鳴樂譜分享碼】！');
    });
    document.getElementById('btn-comp-import').addEventListener('click', () => {
      const parts = document.getElementById('comp-share-code').value.trim().split('-');
      if (parts.length === 10 && parts[0] === 'RES') {
        gameState.customUltimate.instrument = parts[1] === 'GTR' ? 'guitar' : 'piano';
        gameState.customUltimate.notes = parts.slice(2);
        renderComposerGrid(); sound.playSuccessSFX(); showToast('📥 成功載入外部共鳴樂譜碼！');
      }
    });
    document.getElementById('btn-comp-save').addEventListener('click', () => {
      saveGameProgress(); sound.playSuccessSFX(); showToast('🎼 專屬旋律已封印至第 6 奧義！'); composerModal.classList.add('hidden');
    });
    document.getElementById('btn-open-composer').addEventListener('click', () => { renderComposerGrid(); composerModal.classList.remove('hidden'); });
    document.getElementById('btn-close-composer').addEventListener('click', () => composerModal.classList.add('hidden'));

    const codexModal = document.getElementById('codex-modal');
    document.getElementById('btn-open-codex').addEventListener('click', () => codexModal.classList.remove('hidden'));
    document.getElementById('btn-close-codex').addEventListener('click', () => codexModal.classList.add('hidden'));
