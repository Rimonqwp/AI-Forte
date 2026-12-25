/**
     * ============================================================================
     * 3. 3D MUSIC MAGE, NORMAL ATTACK SLASH (HITS MONSTERS & CRYSTAL VEINS)
     * ============================================================================
     */
    const threeHost = document.getElementById('three-canvas-host');
    const worldLabelsLayer = document.getElementById('world-labels-layer');
    const worldDmgLayer = document.getElementById('world-dmg-layer');
    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(48, threeHost.clientWidth / threeHost.clientHeight, 0.1, 200);
    const renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: 'high-performance' });
    renderer.setSize(threeHost.clientWidth, threeHost.clientHeight);
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    renderer.shadowMap.enabled = true;
    renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    threeHost.appendChild(renderer.domElement);

    let camYaw = 0, camPitch = 0.68, camDist = 16.5;
    let isDraggingCam = false, dragStart = { x: 0, y: 0 }, dragMoved = false;

    threeHost.addEventListener('pointerdown', e => {
      isDraggingCam = true; dragMoved = false; dragStart = { x: e.clientX, y: e.clientY };
    });
    window.addEventListener('pointermove', e => {
      if (!isDraggingCam) return;
      const dx = e.clientX - dragStart.x, dy = e.clientY - dragStart.y;
      if (Math.hypot(dx, dy) > 5) dragMoved = true;
      camYaw -= dx * 0.007;
      camPitch = Math.max(0.32, Math.min(1.25, camPitch + dy * 0.006));
      dragStart = { x: e.clientX, y: e.clientY };
    });
    window.addEventListener('pointerup', e => {
      if (isDraggingCam && !dragMoved && !anyModalOpen() && !gameState.encounterTransitioning) handle3DClick(e);
      isDraggingCam = false;
    });
    threeHost.addEventListener('wheel', e => {
      camDist = Math.max(9.5, Math.min(27, camDist + e.deltaY * 0.01));
    }, { passive: true });

    const ambientLight = new THREE.AmbientLight(0x334155, 0.95);
    scene.add(ambientLight);

    const dirLight = new THREE.DirectionalLight(0xfde68a, 1.15);
    dirLight.position.set(18, 28, 16);
    dirLight.castShadow = true;
    dirLight.shadow.mapSize.width = 1024;
    dirLight.shadow.mapSize.height = 1024;
    dirLight.shadow.camera.near = 2;
    dirLight.shadow.camera.far = 80;
    const shadowBound = 28;
    dirLight.shadow.camera.left = -shadowBound; dirLight.shadow.camera.right = shadowBound;
    dirLight.shadow.camera.top = shadowBound; dirLight.shadow.camera.bottom = -shadowBound;
    scene.add(dirLight);

    const playerGroup = new THREE.Group();
    const velvetMat = new THREE.MeshStandardMaterial({ color: 0x17153b, roughness: 0.55, metalness: 0.25 });
    const goldTrimMat = new THREE.MeshStandardMaterial({ color: 0xeab308, roughness: 0.25, metalness: 0.85 });
    const arcaneCyanMat = new THREE.MeshBasicMaterial({ color: 0x38bdf8 });

    const robeBody = new THREE.Mesh(new THREE.ConeGeometry(0.68, 1.65, 16), velvetMat);
    robeBody.position.y = 0.82; robeBody.castShadow = true;
    playerGroup.add(robeBody);

    const robeTrimRing = new THREE.Mesh(new THREE.TorusGeometry(0.67, 0.035, 8, 24), goldTrimMat);
    robeTrimRing.rotation.x = Math.PI / 2; robeTrimRing.position.y = 0.06;
    playerGroup.add(robeTrimRing);

    const capeMesh = new THREE.Mesh(
      new THREE.CylinderGeometry(0.32, 0.72, 1.45, 10, 1, true, Math.PI * 0.65, Math.PI * 0.7),
      new THREE.MeshStandardMaterial({ color: 0x2e1065, roughness: 0.6, side: THREE.DoubleSide })
    );
    capeMesh.position.set(0, 0.88, -0.05);
    playerGroup.add(capeMesh);

    const mageHead = new THREE.Mesh(new THREE.SphereGeometry(0.30, 16, 16), new THREE.MeshStandardMaterial({ color: 0x0f172a, roughness: 0.5 }));
    mageHead.position.y = 1.72;
    playerGroup.add(mageHead);

    const eyeL = new THREE.Mesh(new THREE.SphereGeometry(0.045, 8, 8), arcaneCyanMat);
    eyeL.position.set(-0.10, 1.74, 0.26);
    const eyeR = new THREE.Mesh(new THREE.SphereGeometry(0.045, 8, 8), arcaneCyanMat);
    eyeR.position.set(0.10, 1.74, 0.26);
    playerGroup.add(eyeL, eyeR);

    const hatBrim = new THREE.Mesh(new THREE.CylinderGeometry(0.62, 0.65, 0.05, 20), velvetMat);
    hatBrim.position.y = 1.94;
    playerGroup.add(hatBrim);

    const hatBand = new THREE.Mesh(new THREE.TorusGeometry(0.32, 0.03, 8, 20), goldTrimMat);
    hatBand.rotation.x = Math.PI / 2; hatBand.position.y = 1.98;
    playerGroup.add(hatBand);

    const hatCone = new THREE.Mesh(new THREE.ConeGeometry(0.32, 0.85, 16), velvetMat);
    hatCone.position.set(0, 2.36, -0.04); hatCone.rotation.x = -0.18;
    playerGroup.add(hatCone);

    const staffGroup = new THREE.Group();
    const staffShaft = new THREE.Mesh(new THREE.CylinderGeometry(0.032, 0.042, 2.15, 10), goldTrimMat);
    staffGroup.add(staffShaft);
    const staffHeadRing = new THREE.Mesh(new THREE.TorusGeometry(0.22, 0.03, 10, 24), goldTrimMat);
    staffHeadRing.position.y = 1.18;
    staffGroup.add(staffHeadRing);
    const staffCrystal = new THREE.Mesh(new THREE.OctahedronGeometry(0.14, 0), arcaneCyanMat);
    staffCrystal.position.y = 1.18;
    staffGroup.add(staffCrystal);
    staffGroup.position.set(0.75, 1.25, 0.25); staffGroup.rotation.z = -0.18;
    playerGroup.add(staffGroup);

    const mageAuraRing = new THREE.Mesh(
      new THREE.RingGeometry(0.82, 0.94, 32),
      new THREE.MeshBasicMaterial({ color: 0x38bdf8, side: THREE.DoubleSide, transparent: true, opacity: 0.65 })
    );
    mageAuraRing.rotation.x = -Math.PI / 2; mageAuraRing.position.y = 0.03;
    playerGroup.add(mageAuraRing);

    const playerLight = new THREE.PointLight(0x38bdf8, 1.5, 12);
    playerLight.position.set(0, 2.2, 0.3);
    playerGroup.add(playerLight);

    // Familiar Orbs with Star-Awakening Halo Rings
    const familiarOrb1 = new THREE.Group();
    familiarOrb1.add(new THREE.Mesh(new THREE.OctahedronGeometry(0.22, 1), new THREE.MeshBasicMaterial({ color: 0xfacc15 })));
    const famHalo1 = new THREE.Mesh(new THREE.TorusGeometry(0.36, 0.025, 8, 24), new THREE.MeshBasicMaterial({ color: 0xfef08a }));
    famHalo1.rotation.x = Math.PI / 2;
    familiarOrb1.add(famHalo1);

    const familiarOrb2 = new THREE.Group();
    familiarOrb2.add(new THREE.Mesh(new THREE.OctahedronGeometry(0.22, 1), new THREE.MeshBasicMaterial({ color: 0x38bdf8 })));
    const famHalo2 = new THREE.Mesh(new THREE.TorusGeometry(0.36, 0.025, 8, 24), new THREE.MeshBasicMaterial({ color: 0x7dd3fc }));
    famHalo2.rotation.x = Math.PI / 2;
    familiarOrb2.add(famHalo2);

    playerGroup.add(familiarOrb1, familiarOrb2);
    scene.add(playerGroup);

    const waypointRing = new THREE.Mesh(
      new THREE.RingGeometry(0.35, 0.55, 24),
      new THREE.MeshBasicMaterial({ color: 0x38bdf8, side: THREE.DoubleSide })
    );
    waypointRing.rotation.x = -Math.PI / 2; waypointRing.position.y = 0.04; waypointRing.visible = false;
    scene.add(waypointRing);

    const biomeGroup = new THREE.Group();
    scene.add(biomeGroup);
    let worldEntities = [];
    let shockwaveMeshes = [];
    let arcaneSlashes = [];
    let envAnimItems = [];
    let ambientParticles = null;
    let skyRingGroup = null;

    const groundPlane = new THREE.Mesh(
      new THREE.PlaneGeometry(68, 68),
      new THREE.MeshStandardMaterial({ color: 0x111d1c, roughness: 0.85, metalness: 0.15 })
    );
    groundPlane.rotation.x = -Math.PI / 2; groundPlane.receiveShadow = true;
    scene.add(groundPlane);

    function cleanupOverworldProjectiles() {
      for (let i = arcaneSlashes.length - 1; i >= 0; i--) {
        scene.remove(arcaneSlashes[i].mesh);
      }
      arcaneSlashes = [];
    }

    function spawnFloating3DDamage(worldX, worldY, worldZ, text, isCrit = false) {
      const proj = new THREE.Vector3(worldX, worldY, worldZ);
      proj.project(camera);
      if (proj.z > 1) return;
      const sx = (proj.x * 0.5 + 0.5) * threeHost.clientWidth;
      const sy = (-proj.y * 0.5 + 0.5) * threeHost.clientHeight;
      const el = document.createElement('div');
      el.className = `floating-dmg-popup font-epic font-black ${isCrit ? 'text-xl text-amber-300' : 'text-base text-cyan-200'}`;
      el.style.left = `${sx}px`;
      el.style.top = `${sy}px`;
      el.textContent = text;
      worldDmgLayer.appendChild(el);
      setTimeout(() => el.remove(), 920);
    }

    function triggerBattleEncounterTransition(monster, openingDmg) {
      if (gameState.encounterTransitioning || anyModalOpen()) return;
      cleanupOverworldProjectiles();
      gameState.encounterTransitioning = true;
      gameState.targetPos = null;
      waypointRing.visible = false;
      gameState.encounterCamTarget = { x: monster.x, z: monster.z };

      triggerScreenShake();
      trigger3DShockwave(0xfacc15);
      sound.playEncounterClimaxSFX();

      const overlay = document.getElementById('encounter-transition-overlay');
      document.getElementById('encounter-subtext').textContent =
        `奧術音刃先制斬擊 -${openingDmg} HP！準備聆聽【${monster.name}】的旋律`;
      overlay.classList.remove('hidden');

      setTimeout(() => {
        overlay.classList.add('hidden');
        gameState.encounterTransitioning = false;
        gameState.encounterCamTarget = null;
        openMonsterBattle(monster, openingDmg);
      }, 820);
    }

    function performOverworldNormalAttack() {
      if (anyModalOpen() || gameState.encounterTransitioning) return;
      const now = performance.now();
      if (now - gameState.lastNormalAtkTime < 220) return;

      if (now - gameState.lastNormalAtkTime > 1800) gameState.normalComboStep = 1;
      const step = gameState.normalComboStep;
      gameState.lastNormalAtkTime = now;
      gameState.slashAnimTimer = 0.28;

      const w = getEquippedWeapon();
      const inst = w && w.category === 'guitar' ? 'guitar' : 'piano';
      sound.playNormalAttackSFX(step, inst);

      // Auto-aim gently toward nearest monster or unbroken crystal vein within 12.5 units
      let aimYaw = playerGroup.rotation.y;
      let nearestTarget = null, nearestD = 12.5;
      worldEntities.forEach(ent => {
        const activeMonster = ent.kind === 'monster' && ent.ref.respawnTimer <= 0;
        const activeVein = ent.kind === 'vein' && ent.ref.respawnTimer <= 0;
        if (activeMonster || activeVein) {
          const d = Math.hypot(ent.x - gameState.playerPos.x, ent.z - gameState.playerPos.z);
          if (d < nearestD) { nearestD = d; nearestTarget = ent; }
        }
      });
      if (nearestTarget) {
        aimYaw = Math.atan2(nearestTarget.x - gameState.playerPos.x, nearestTarget.z - gameState.playerPos.z);
        playerGroup.rotation.y = aimYaw;
      }

      const slashGroup = new THREE.Group();
      const slashColor = step === 3 ? 0xfacc15 : (step === 2 ? 0xc084fc : 0x38bdf8);
      const bladeMesh = new THREE.Mesh(
        new THREE.TorusGeometry(step === 3 ? 0.95 : 0.65, 0.11, 8, 20, Math.PI * 1.15),
        new THREE.MeshBasicMaterial({ color: slashColor })
      );
      bladeMesh.rotation.x = Math.PI / 2;
      bladeMesh.rotation.z = -Math.PI * 0.57;
      slashGroup.add(bladeMesh);

      const coreOrb = new THREE.Mesh(
        new THREE.OctahedronGeometry(step === 3 ? 0.34 : 0.22, 0),
        new THREE.MeshBasicMaterial({ color: 0xffffff })
      );
      slashGroup.add(coreOrb);

      slashGroup.position.set(gameState.playerPos.x + Math.sin(aimYaw) * 1.0, 1.25, gameState.playerPos.z + Math.cos(aimYaw) * 1.0);
      slashGroup.rotation.y = aimYaw;
      scene.add(slashGroup);

      const stats = getPlayerTotalStats();
      const stepMult = step === 3 ? 1.35 : (step === 2 ? 1.05 : 0.85);
      const harmonicSkill = 1.0 + (gameState.skills.p_harmonic_strike || 0) * 0.15;
      const dmg = Math.max(10, Math.round(stats.totalAtk * stepMult * harmonicSkill));

      arcaneSlashes.push({
        mesh: slashGroup,
        vx: Math.sin(aimYaw) * 26,
        vz: Math.cos(aimYaw) * 26,
        life: 0.45,
        step,
        dmg,
        hitIds: new Set()
      });

      gameState.normalComboStep = step >= 3 ? 1 : step + 1;
      const pill = document.getElementById('overworld-combo-pill');
      if (pill) pill.textContent = `${gameState.normalComboStep}段 · 斬擊`;
    }

    document.getElementById('btn-overworld-normal-atk').addEventListener('click', e => {
      e.stopPropagation();
      performOverworldNormalAttack();
    });

    function createRunePortal3D(x, z, colorHex) {
      const g = new THREE.Group();
      const ring = new THREE.Mesh(
        new THREE.TorusGeometry(1.3, 0.11, 12, 32),
        new THREE.MeshStandardMaterial({ color: colorHex, emissive: colorHex, emissiveIntensity: 0.9, metalness: 0.8 })
      );
      ring.position.y = 1.45; g.add(ring);
      const base = new THREE.Mesh(
        new THREE.CylinderGeometry(1.45, 1.65, 0.18, 24),
        new THREE.MeshStandardMaterial({ color: 0x1e293b, metalness: 0.7, roughness: 0.3 })
      );
      base.position.y = 0.09; g.add(base);
      const pLight = new THREE.PointLight(colorHex, 1.4, 9);
      pLight.position.y = 1.8; g.add(pLight);
      g.position.set(x, 0, z);
      biomeGroup.add(g);
      return g;
    }

    function createSealedChest3D(chest) {
      const g = new THREE.Group();
      const body = new THREE.Mesh(
        new THREE.BoxGeometry(1.2, 0.75, 0.85),
        new THREE.MeshStandardMaterial({ color: chest.opened ? 0x334155 : 0x78350f, roughness: 0.4, metalness: 0.6 })
      );
      body.position.y = 0.38; body.castShadow = true; g.add(body);

      const trim = new THREE.Mesh(
        new THREE.BoxGeometry(1.26, 0.14, 0.91),
        new THREE.MeshStandardMaterial({ color: chest.opened ? 0x64748b : 0xfbbf24, metalness: 0.85, roughness: 0.25 })
      );
      trim.position.y = 0.72; g.add(trim);

      if (!chest.opened) {
        const sealOrb = new THREE.Mesh(
          new THREE.OctahedronGeometry(0.28, 0),
          new THREE.MeshBasicMaterial({ color: 0x34d399 })
        );
        sealOrb.position.y = 1.35;
        g.add(sealOrb);
        envAnimItems.push({ mesh: sealOrb, type: 'spinFloat', baseY: 1.35, speed: 2.5 });

        const cLight = new THREE.PointLight(0x34d399, 1.3, 8);
        cLight.position.y = 1.4; g.add(cLight);
      }

      g.position.set(chest.x, 0, chest.z);
      biomeGroup.add(g);
      return g;
    }

    function createCrystalVein3D(vein) {
      const g = new THREE.Group();
      const mat = new THREE.MeshStandardMaterial({
        color: 0x2dd4bf, emissive: 0x0d9488, emissiveIntensity: 0.75, roughness: 0.18, metalness: 0.4
      });
      for (let i = 0; i < 4; i++) {
        const h = 0.9 + i * 0.35;
        const shard = new THREE.Mesh(new THREE.OctahedronGeometry(0.32, 0), mat);
        shard.scale.set(0.75, h * 1.6, 0.75);
        shard.position.set((i - 1.5) * 0.32, h * 0.5, (i % 2) * 0.25);
        shard.rotation.z = (i - 1.5) * 0.25;
        shard.castShadow = true;
        g.add(shard);
      }
      const vLight = new THREE.PointLight(0x2dd4bf, 1.1, 7);
      vLight.position.y = 1.2; g.add(vLight);
      g.position.set(vein.x, 0, vein.z);
      biomeGroup.add(g);
      return g;
    }

    function createNPC3D(npc) {
      const g = new THREE.Group();
      if (npc.propType === 'monolith') {
        const stone = new THREE.Mesh(new THREE.BoxGeometry(1.15, 2.4, 0.45), new THREE.MeshStandardMaterial({ color: 0x334155, roughness: 0.65, metalness: 0.4 }));
        stone.position.y = 1.2; stone.castShadow = true; g.add(stone);
        const crystalTop = new THREE.Mesh(new THREE.OctahedronGeometry(0.32, 0), new THREE.MeshBasicMaterial({ color: npc.orbColor }));
        crystalTop.position.y = 2.8; g.add(crystalTop);
      } else {
        const robe = new THREE.Mesh(new THREE.ConeGeometry(0.62, 1.6, 14), new THREE.MeshStandardMaterial({ color: npc.robeColor || 0x1e1b4b, roughness: 0.55 }));
        robe.position.y = 0.8; robe.castShadow = true; g.add(robe);
        const head = new THREE.Mesh(new THREE.SphereGeometry(0.28, 14, 14), new THREE.MeshStandardMaterial({ color: 0xe2c6a6, roughness: 0.6 }));
        head.position.y = 1.72; g.add(head);
        if (npc.hatColor) {
          const hat = new THREE.Mesh(new THREE.ConeGeometry(0.36, 0.75, 14), new THREE.MeshStandardMaterial({ color: npc.hatColor, roughness: 0.5 }));
          hat.position.y = 2.22; g.add(hat);
        }
        if (npc.propType === 'anvil') {
          const anvil = new THREE.Mesh(new THREE.BoxGeometry(0.85, 0.55, 0.45), new THREE.MeshStandardMaterial({ color: 0x475569, metalness: 0.85, roughness: 0.25 }));
          anvil.position.set(1.05, 0.28, 0.2); anvil.castShadow = true; g.add(anvil);
        }
        if (npc.propType === 'crystal') {
          const crys = new THREE.Mesh(new THREE.OctahedronGeometry(0.48, 0), new THREE.MeshStandardMaterial({ color: 0x2dd4bf, emissive: 0x0d9488, emissiveIntensity: 0.7 }));
          crys.position.set(1.0, 0.65, 0.2); g.add(crys);
        }
        const questDiamond = new THREE.Mesh(new THREE.OctahedronGeometry(0.24, 0), new THREE.MeshBasicMaterial({ color: npc.orbColor || 0xfacc15 }));
        questDiamond.position.y = 2.65; g.add(questDiamond);
      }
      const nLight = new THREE.PointLight(npc.orbColor || 0xfacc15, 1.1, 7);
      nLight.position.y = 2.0; g.add(nLight);
      g.position.set(npc.x, 0, npc.z);
      biomeGroup.add(g);
      return g;
    }

    function createMonster3D(m) {
      const g = new THREE.Group();
      const matColor = m.isBoss ? 0x7f1d1d : (m.affinity === 'major' ? 0xb45309 : 0x3730a3);
      const emissiveHex = m.isBoss ? 0xf43f5e : (m.affinity === 'major' ? 0xf59e0b : 0x6366f1);
      const scale = m.isBoss ? 1.85 : 1.0;

      const core = new THREE.Mesh(
        m.isBoss ? new THREE.OctahedronGeometry(1.05, 0) : new THREE.DodecahedronGeometry(0.72, 0),
        new THREE.MeshStandardMaterial({ color: matColor, emissive: emissiveHex, emissiveIntensity: 0.4, roughness: 0.35, metalness: 0.7 })
      );
      core.position.y = 1.15 * scale; core.castShadow = true; g.add(core);

      const eyeMat = new THREE.MeshBasicMaterial({ color: 0xff2a55 });
      const e1 = new THREE.Mesh(new THREE.SphereGeometry(0.11 * scale, 8, 8), eyeMat);
      e1.position.set(-0.24 * scale, 1.25 * scale, 0.58 * scale);
      const e2 = new THREE.Mesh(new THREE.SphereGeometry(0.11 * scale, 8, 8), eyeMat);
      e2.position.set(0.24 * scale, 1.25 * scale, 0.58 * scale);
      g.add(e1, e2);

      const threatRing = new THREE.Mesh(
        new THREE.RingGeometry(0.85 * scale, 1.02 * scale, 24),
        new THREE.MeshBasicMaterial({ color: 0xf43f5e, side: THREE.DoubleSide, transparent: true, opacity: 0.7 })
      );
      threatRing.rotation.x = -Math.PI / 2; threatRing.position.y = 0.04;
      g.add(threatRing);

      g.position.set(m.x, 0, m.z);
      biomeGroup.add(g);
      return g;
    }

    function createFloatingWorldLabel(ent) {
      const el = document.createElement('div');
      el.className = 'world-tag select-none';
      if (ent.kind === 'npc') {
        el.innerHTML = `
          <div class="px-2.5 py-1 rounded-lg bg-slate-950/90 border border-amber-400/80 shadow-lg text-center backdrop-blur-sm hover:border-cyan-300 transition">
            <div class="text-[11px] font-black text-amber-200 whitespace-nowrap">${ent.ref.name}</div>
            <div class="text-[9px] font-bold text-cyan-300 whitespace-nowrap">${ent.ref.role}</div>
          </div>
        `;
      } else if (ent.kind === 'chest') {
        el.innerHTML = `
          <div class="px-2.5 py-1 rounded-lg bg-slate-950/90 border ${ent.ref.opened ? 'border-slate-600 opacity-60' : 'border-emerald-400'} shadow-lg text-center backdrop-blur-sm hover:border-amber-300 transition">
            <div class="text-[11px] font-black ${ent.ref.opened ? 'text-slate-400' : 'text-emerald-300'} whitespace-nowrap">💎 ${ent.ref.name}</div>
            <div class="text-[9px] font-bold text-amber-200 whitespace-nowrap">${ent.ref.opened ? '✓ 已開啟' : '🔐 3音密碼解鎖 SR/SSR'}</div>
          </div>
        `;
      } else if (ent.kind === 'vein') {
        el.innerHTML = `
          <div class="px-2 py-0.5 rounded-lg bg-slate-950/85 border border-teal-400/80 shadow text-center backdrop-blur-sm">
            <div class="text-[10px] font-black text-teal-200 whitespace-nowrap">⛏️ ${ent.ref.name} (${ent.ref.hp}/${ent.ref.maxHp})</div>
            <div class="text-[8px] font-bold text-cyan-300 whitespace-nowrap">按 [空白鍵/J] 音刃劈開</div>
          </div>
        `;
      } else {
        const affTag = ent.ref.affinity === 'major' ? '☀️大調弱點' : '🌙小調弱點';
        el.innerHTML = `
          <div class="px-2.5 py-1 rounded-lg bg-slate-950/90 border ${ent.ref.isBoss ? 'border-rose-400' : 'border-rose-600/80'} shadow-lg text-center backdrop-blur-sm hover:border-amber-300 transition">
            <div class="text-[11px] font-black ${ent.ref.isBoss ? 'text-rose-300' : 'text-rose-200'} whitespace-nowrap">
              Lv.${ent.ref.lv} ${ent.ref.name}
            </div>
            <div class="w-24 h-1.5 bg-slate-900 rounded-full overflow-hidden border border-rose-800 mx-auto my-0.5">
              <div class="monster-tag-hp h-full bg-rose-500" style="width: ${Math.max(0, Math.round((ent.ref.hp / ent.ref.maxHp) * 100))}%;"></div>
            </div>
            <div class="text-[9px] font-bold text-amber-300 whitespace-nowrap">${affTag}</div>
          </div>
        `;
      }
      el.addEventListener('click', e => {
        e.stopPropagation();
        const dist = Math.hypot(gameState.playerPos.x - ent.x, gameState.playerPos.z - ent.z);
        if (dist <= 6.5) {
          triggerInteractable(ent);
        } else {
          gameState.targetPos = { x: ent.x, z: ent.z + 1.8 };
          waypointRing.position.set(ent.x, 0.05, ent.z + 1.8);
          waypointRing.visible = true;
          showToast(`🪄 魔導師正前往「${ent.ref.name}」...`);
        }
      });
      worldLabelsLayer.appendChild(el);
      return el;
    }

    function build3DBiome(biomeId, keepPlayerPos = false) {
      gameState.currentBiome = biomeId;
      const b = biomesData[biomeId];
      document.getElementById('ui-biome-title').textContent = b.title;
      document.getElementById('ui-biome-sub').textContent = b.subtitle;
      document.getElementById('ui-biome-title-mobile').textContent = b.title;

      while (biomeGroup.children.length > 0) biomeGroup.remove(biomeGroup.children[0]);
      worldLabelsLayer.innerHTML = '';
      worldEntities = [];
      envAnimItems = [];

      scene.fog = new THREE.FogExp2(b.fogColor, 0.022);
      scene.background = new THREE.Color(b.fogColor);
      groundPlane.material.color.setHex(b.groundColor);

      const gridHelper = new THREE.GridHelper(64, 32, b.accentColor, 0x1e293b);
      gridHelper.position.y = 0.015;
      gridHelper.material.transparent = true;
      gridHelper.material.opacity = 0.35;
      biomeGroup.add(gridHelper);

      const plazaDisc = new THREE.Mesh(
        new THREE.CircleGeometry(4.4, 36),
        new THREE.MeshStandardMaterial({ color: 0x1e293b, roughness: 0.7, metalness: 0.4 })
      );
      plazaDisc.rotation.x = -Math.PI / 2;
      plazaDisc.position.set(0, 0.02, 5.5);
      plazaDisc.receiveShadow = true;
      biomeGroup.add(plazaDisc);

      const plazaRing = new THREE.Mesh(
        new THREE.RingGeometry(4.15, 4.45, 36),
        new THREE.MeshBasicMaterial({ color: b.accentColor, side: THREE.DoubleSide })
      );
      plazaRing.rotation.x = -Math.PI / 2;
      plazaRing.position.set(0, 0.03, 5.5);
      biomeGroup.add(plazaRing);

      const stoneMat = new THREE.MeshStandardMaterial({ color: 0x334155, roughness: 0.85, metalness: 0.2 });
      const pathTargets = [
        { x: 0, z: -15.5 },
        { x: -7.5, z: -2.0 },
        { x: 6.5, z: 2.0 },
        { x: -11.5, z: 3.5 },
        { x: 11.5, z: 3.5 }
      ];
      pathTargets.forEach(pt => {
        const steps = 12;
        for (let s = 1; s < steps; s++) {
          const t = s / steps;
          const sx = pt.x * t + Math.sin(s * 1.3) * 0.25;
          const sz = 5.5 + (pt.z - 5.5) * t;
          const slab = new THREE.Mesh(
            new THREE.CylinderGeometry(0.42 + (s % 2) * 0.14, 0.48, 0.06, 7),
            stoneMat
          );
          slab.position.set(sx, 0.03, sz);
          slab.rotation.y = s * 0.8;
          slab.receiveShadow = true;
          biomeGroup.add(slab);
        }
      });

      const altarGroup = new THREE.Group();
      const altarBase = new THREE.Mesh(
        new THREE.CylinderGeometry(3.6, 4.2, 0.35, 24),
        new THREE.MeshStandardMaterial({ color: 0x1e1b2e, roughness: 0.5, metalness: 0.6 })
      );
      altarBase.position.y = 0.18;
      altarBase.receiveShadow = true;
      altarGroup.add(altarBase);

      const altarRuneRing = new THREE.Mesh(
        new THREE.RingGeometry(2.8, 3.2, 32),
        new THREE.MeshBasicMaterial({ color: 0xf43f5e, side: THREE.DoubleSide })
      );
      altarRuneRing.rotation.x = -Math.PI / 2;
      altarRuneRing.position.y = 0.37;
      altarGroup.add(altarRuneRing);

      [-3.2, 3.2].forEach(ox => {
        const col = new THREE.Mesh(
          new THREE.BoxGeometry(0.85, 5.4, 0.85),
          new THREE.MeshStandardMaterial({ color: 0x1e293b, roughness: 0.4, metalness: 0.7 })
        );
        col.position.set(ox, 2.7, -2.2);
        col.castShadow = true;
        altarGroup.add(col);

        const capOrb = new THREE.Mesh(
          new THREE.OctahedronGeometry(0.45, 0),
          new THREE.MeshBasicMaterial({ color: 0xf43f5e })
        );
        capOrb.position.set(ox, 5.9, -2.2);
        altarGroup.add(capOrb);
        envAnimItems.push({ mesh: capOrb, type: 'spinFloat', baseY: 5.9, speed: 2.2 });
      });
      const lintel = new THREE.Mesh(
        new THREE.BoxGeometry(7.6, 0.65, 1.0),
        new THREE.MeshStandardMaterial({ color: 0x0f172a, roughness: 0.5, metalness: 0.6 })
      );
      lintel.position.set(0, 5.2, -2.2);
      altarGroup.add(lintel);
      altarGroup.position.set(0, 0, -16.2);
      biomeGroup.add(altarGroup);

      const pillarMat = new THREE.MeshStandardMaterial({
        color: biomeId === 'ch3' ? 0x1e3a8a : (biomeId === 'ch2' ? 0x451a03 : 0x1e293b),
        roughness: 0.5, metalness: 0.6
      });
      for (let i = 0; i < 20; i++) {
        const angle = (Math.PI * 2 * i) / 20;
        const radius = 20.5 + (i % 3) * 2.5;
        const px = Math.cos(angle) * radius;
        const pz = Math.sin(angle) * radius;
        const h = 4.0 + (i % 4) * 1.8;

        const pillar = new THREE.Mesh(new THREE.CylinderGeometry(0.65, 0.9, h, 8), pillarMat);
        pillar.position.set(px, h / 2, pz);
        pillar.castShadow = true;
        biomeGroup.add(pillar);

        if (biomeId === 'ch2') {
          const pipe = new THREE.Mesh(
            new THREE.CylinderGeometry(0.28, 0.28, h * 0.7, 12),
            new THREE.MeshStandardMaterial({ color: 0xd97706, metalness: 0.9, roughness: 0.2 })
          );
          pipe.position.set(px + 0.55, h * 0.55, pz);
          biomeGroup.add(pipe);
        } else if (biomeId === 'ch3') {
          const spire = new THREE.Mesh(
            new THREE.ConeGeometry(0.75, 2.8, 6),
            new THREE.MeshStandardMaterial({ color: 0x38bdf8, emissive: 0x0284c7, emissiveIntensity: 0.5, roughness: 0.15 })
          );
          spire.position.set(px, h + 1.1, pz);
          biomeGroup.add(spire);
        }

        if (i % 4 === 0) {
          const lanternOrb = new THREE.Mesh(
            new THREE.SphereGeometry(0.28, 10, 10),
            new THREE.MeshBasicMaterial({ color: b.accentColor })
          );
          lanternOrb.position.set(px, h + 0.45, pz);
          biomeGroup.add(lanternOrb);

          const brazierLight = new THREE.PointLight(b.accentColor, 1.35, 15);
          brazierLight.position.set(px, h + 0.8, pz);
          biomeGroup.add(brazierLight);
        }
      }

      const crystalMat = new THREE.MeshStandardMaterial({
        color: biomeId === 'ch3' ? 0x7dd3fc : (biomeId === 'ch2' ? 0xfbbf24 : 0x2dd4bf),
        emissive: biomeId === 'ch3' ? 0x0369a1 : (biomeId === 'ch2' ? 0xb45309 : 0x0f766e),
        emissiveIntensity: 0.55,
        roughness: 0.2,
        metalness: 0.4
      });
      const foliageMat = new THREE.MeshStandardMaterial({
        color: biomeId === 'ch3' ? 0x1e40af : (biomeId === 'ch2' ? 0x7c2d12 : 0x064e3b),
        roughness: 0.8
      });
      const trunkMat = new THREE.MeshStandardMaterial({ color: 0x291d18, roughness: 0.9 });

      for (let k = 0; k < 42; k++) {
        const ang = k * 2.39996;
        const dist = 7.5 + (k % 11) * 1.15;
        const sx = Math.cos(ang) * dist;
        const sz = Math.sin(ang) * dist;

        if (Math.abs(sx) < 3.5 && sz > -14 && sz < 9) continue;

        if (k % 3 === 0) {
          const tree = new THREE.Group();
          const trunk = new THREE.Mesh(new THREE.CylinderGeometry(0.18, 0.34, 1.8, 7), trunkMat);
          trunk.position.y = 0.9;
          trunk.castShadow = true;
          tree.add(trunk);

          const crown1 = new THREE.Mesh(new THREE.ConeGeometry(1.15, 2.1, 7), foliageMat);
          crown1.position.y = 2.3;
          crown1.castShadow = true;
          tree.add(crown1);

          const crown2 = new THREE.Mesh(new THREE.ConeGeometry(0.82, 1.7, 7), foliageMat);
          crown2.position.y = 3.35;
          tree.add(crown2);

          tree.position.set(sx, 0, sz);
          biomeGroup.add(tree);
          envAnimItems.push({ mesh: tree, type: 'sway', phase: k * 0.7 });
        } else if (k % 3 === 1) {
          const cluster = new THREE.Group();
          for (let c = 0; c < 3; c++) {
            const ch = 0.7 + c * 0.45;
            const shard = new THREE.Mesh(new THREE.OctahedronGeometry(0.24 + c * 0.06, 0), crystalMat);
            shard.scale.set(0.7, ch * 1.6, 0.7);
            shard.position.set((c - 1) * 0.28, ch * 0.45, (c % 2) * 0.2);
            shard.rotation.z = (c - 1) * 0.22;
            cluster.add(shard);
          }
          cluster.position.set(sx, 0, sz);
          biomeGroup.add(cluster);
        } else {
          const mush = new THREE.Group();
          const stem = new THREE.Mesh(new THREE.CylinderGeometry(0.06, 0.09, 0.35, 6), stoneMat);
          stem.position.y = 0.17;
          const cap = new THREE.Mesh(new THREE.SphereGeometry(0.24, 10, 8, 0, Math.PI * 2, 0, Math.PI * 0.55), crystalMat);
          cap.position.y = 0.32;
          mush.add(stem, cap);
          mush.position.set(sx, 0, sz);
          biomeGroup.add(mush);
          envAnimItems.push({ mesh: mush, type: 'sway', phase: k * 1.1 });
        }
      }

      skyRingGroup = new THREE.Group();
      const outerAstrolabe = new THREE.Mesh(
        new THREE.TorusGeometry(18, 0.12, 8, 64),
        new THREE.MeshBasicMaterial({ color: b.accentColor, transparent: true, opacity: 0.35 })
      );
      outerAstrolabe.rotation.x = Math.PI / 2.3;
      const innerAstrolabe = new THREE.Mesh(
        new THREE.TorusGeometry(13.5, 0.09, 8, 48),
        new THREE.MeshBasicMaterial({ color: 0x38bdf8, transparent: true, opacity: 0.3 })
      );
      innerAstrolabe.rotation.x = Math.PI / 1.8;
      skyRingGroup.add(outerAstrolabe, innerAstrolabe);
      skyRingGroup.position.set(0, 14, -4);
      biomeGroup.add(skyRingGroup);

      const pCount = 360;
      const pGeo = new THREE.BufferGeometry();
      const pPos = new Float32Array(pCount * 3);
      for (let i = 0; i < pCount; i++) {
        pPos[i * 3]     = (Math.random() - 0.5) * 48;
        pPos[i * 3 + 1] = 0.3 + Math.random() * 11;
        pPos[i * 3 + 2] = (Math.random() - 0.5) * 48;
      }
      pGeo.setAttribute('position', new THREE.BufferAttribute(pPos, 3));
      const pMat = new THREE.PointsMaterial({
        color: biomeId === 'ch3' ? 0xe0f2fe : (biomeId === 'ch2' ? 0xfbbf24 : 0x5eead4),
        size: biomeId === 'ch3' ? 0.24 : 0.22,
        transparent: true,
        opacity: 0.85
      });
      ambientParticles = new THREE.Points(pGeo, pMat);
      biomeGroup.add(ambientParticles);

      (biomeNPCsMap[biomeId] || []).forEach(npc => {
        const mesh = createNPC3D(npc);
        const ent = { kind: 'npc', ref: npc, mesh, x: npc.x, z: npc.z, labelEl: null };
        ent.labelEl = createFloatingWorldLabel(ent);
        worldEntities.push(ent);
      });

      const sharedPortals = [
        { id: 'babel_portal', type: 'babel', name: '🗼 巴別音律之塔', role: '古典名曲試煉傳送門', x: -11.5, z: 3.5, portalColor: 0xfacc15 },
        { id: 'world_portal', type: 'worldmap', name: '🗺️ 章節傳送符文陣', role: '前往其他 3D 章節', x: 11.5, z: 3.5, portalColor: 0x38bdf8 }
      ];
      sharedPortals.forEach(p => {
        const mesh = createRunePortal3D(p.x, p.z, p.portalColor);
        const ent = { kind: 'npc', ref: p, mesh, x: p.x, z: p.z, labelEl: null };
        ent.labelEl = createFloatingWorldLabel(ent);
        worldEntities.push(ent);
      });

      // Spawn Sealed Musical Treasure Chests
      (biomeChestsMap[biomeId] || []).forEach(chest => {
        const mesh = createSealedChest3D(chest);
        const ent = { kind: 'chest', ref: chest, mesh, x: chest.x, z: chest.z, labelEl: null };
        ent.labelEl = createFloatingWorldLabel(ent);
        worldEntities.push(ent);
      });

      // Spawn Slashable Resonance Crystal Veins
      (biomeVeinsMap[biomeId] || []).forEach(vein => {
        if (vein.respawnTimer <= 0) {
          const mesh = createCrystalVein3D(vein);
          const ent = { kind: 'vein', ref: vein, mesh, x: vein.x, z: vein.z, labelEl: null };
          ent.labelEl = createFloatingWorldLabel(ent);
          worldEntities.push(ent);
        }
      });

      (biomeMonstersMap[biomeId] || []).forEach(m => {
        if (m.respawnTimer <= 0) {
          if (!keepPlayerPos) { m.x = m.homeX; m.z = m.homeZ; }
          const mesh = createMonster3D(m);
          const ent = { kind: 'monster', ref: m, mesh, x: m.x, z: m.z, labelEl: null };
          ent.labelEl = createFloatingWorldLabel(ent);
          worldEntities.push(ent);
        }
      });

      if (!keepPlayerPos) {
        gameState.playerPos = { x: 0, z: 6.5 };
        gameState.targetPos = null;
        waypointRing.visible = false;
      }
      saveGameProgress();
    }

    const raycaster = new THREE.Raycaster();
    const pointerNDC = new THREE.Vector2();

    function handle3DClick(e) {
      sound.init();
      const rect = renderer.domElement.getBoundingClientRect();
      pointerNDC.x = ((e.clientX - rect.left) / rect.width) * 2 - 1;
      pointerNDC.y = -((e.clientY - rect.top) / rect.height) * 2 + 1;
      raycaster.setFromCamera(pointerNDC, camera);

      for (const ent of worldEntities) {
        if ((ent.kind === 'monster' || ent.kind === 'vein') && ent.ref.respawnTimer > 0) continue;
        const hits = raycaster.intersectObjects(ent.mesh.children, true);
        if (hits.length > 0) {
          if (Math.hypot(gameState.playerPos.x - ent.x, gameState.playerPos.z - ent.z) <= 6.5) {
            triggerInteractable(ent);
          } else {
            gameState.targetPos = { x: ent.x, z: ent.z + 1.8 };
            waypointRing.position.set(ent.x, 0.05, ent.z + 1.8);
            waypointRing.visible = true;
          }
          return;
        }
      }

      const groundHits = raycaster.intersectObject(groundPlane);
      if (groundHits.length > 0) {
        const pt = groundHits[0].point;
        const tx = Math.max(-24, Math.min(24, pt.x));
        const tz = Math.max(-24, Math.min(24, pt.z));
        gameState.targetPos = { x: tx, z: tz };
        waypointRing.position.set(tx, 0.05, tz);
        waypointRing.visible = true;
      }
    }

    const radarCanvas = document.getElementById('radarCanvas');
    const radarCtx = radarCanvas.getContext('2d');

    function drawMiniRadar() {
      const w = radarCanvas.width, h = radarCanvas.height;
      const cx = w / 2, cy = h / 2, r = cx - 3;
      radarCtx.clearRect(0, 0, w, h);

      radarCtx.strokeStyle = 'rgba(212, 168, 83, 0.35)';
      radarCtx.lineWidth = 1;
      radarCtx.beginPath(); radarCtx.arc(cx, cy, r * 0.55, 0, Math.PI * 2); radarCtx.stroke();

      radarCtx.fillStyle = '#38bdf8';
      radarCtx.beginPath(); radarCtx.arc(cx, cy, 3.2, 0, Math.PI * 2); radarCtx.fill();

      const scale = r / 24;
      worldEntities.forEach(ent => {
        if ((ent.kind === 'monster' || ent.kind === 'vein') && ent.ref.respawnTimer > 0) return;
        const dx = (ent.x - gameState.playerPos.x) * scale;
        const dz = (ent.z - gameState.playerPos.z) * scale;
        if (Math.hypot(dx, dz) > r) return;

        if (ent.kind === 'monster') {
          radarCtx.fillStyle = ent.ref.isBoss ? '#ff2a55' : '#f43f5e';
        } else if (ent.kind === 'chest') {
          radarCtx.fillStyle = ent.ref.opened ? '#64748b' : '#34d399';
        } else if (ent.kind === 'vein') {
          radarCtx.fillStyle = '#2dd4bf';
        } else {
          radarCtx.fillStyle = ent.ref.portalColor ? '#22d3ee' : '#facc15';
        }
        radarCtx.beginPath();
        radarCtx.arc(cx + dx, cy + dz, ent.ref.isBoss ? 3.5 : 2.5, 0, Math.PI * 2);
        radarCtx.fill();
      });
    }
