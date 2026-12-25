/**
     * ============================================================================
     * 8. MAIN 3D SIMULATION LOOP, SLASH HIT DETECTION (MONSTERS & CRYSTAL VEINS)
     * ============================================================================
     */
    const npcPrompt = document.getElementById('npc-prompt');
    const npcPromptText = document.getElementById('npc-prompt-text');

    function anyModalOpen() {
      return !challengeModal.classList.contains('hidden') ||
             !npcDialogueModal.classList.contains('hidden') ||
             !bagModal.classList.contains('hidden') ||
             !forgeModal.classList.contains('hidden') ||
             !gatherModal.classList.contains('hidden') ||
             !babelModal.classList.contains('hidden') ||
             !abyssModal.classList.contains('hidden') ||
             !skillsModal.classList.contains('hidden') ||
             !familiarsModal.classList.contains('hidden') ||
             !composerModal.classList.contains('hidden') ||
             !worldmapModal.classList.contains('hidden') ||
             !codexModal.classList.contains('hidden') ||
             !document.getElementById('help-modal').classList.contains('hidden');
    }

    function triggerInteractable(ent) {
      if (!ent) return;
      if (ent.kind === 'npc') openNPCDialogue(ent.ref);
      else if (ent.kind === 'chest') openSealedChestChallenge(ent.ref);
      else if (ent.kind === 'vein') performOverworldNormalAttack();
      else if (ent.kind === 'monster') openMonsterBattle(ent.ref, 0);
    }

    window.addEventListener('keydown', e => {
      const k = e.key.toLowerCase();
      gameState.keys[k] = true;

      // Perfect Parry Trigger inside Battle Modal
      if (gameState.parryState.active && !e.repeat && (e.code === 'Space' || k === 'e' || k === 'j')) {
        e.preventDefault();
        resolveParryAttempt(true);
        return;
      }

      if (gatherState.running && !gatherState.tunerOnly && !e.repeat) {
        if (k === 'd') pressRhythmLane(0);
        if (k === 'f') pressRhythmLane(1);
        if (k === 'j') pressRhythmLane(2);
        if (k === 'k') pressRhythmLane(3);
        return;
      }

      if (anyModalOpen()) return;
      if (e.code === 'Space' || k === 'j') {
        e.preventDefault();
        performOverworldNormalAttack();
      }
      if (['1', '2', '3', '4', '5', '6'].includes(e.key)) triggerUltimate(parseInt(e.key, 10));
      if (k === 'e' && gameState.activeInteractable) triggerInteractable(gameState.activeInteractable);
    });

    window.addEventListener('keyup', e => {
      const k = e.key.toLowerCase();
      gameState.keys[k] = false;
      if (k === 'd') releaseRhythmLane(0);
      if (k === 'f') releaseRhythmLane(1);
      if (k === 'j') releaseRhythmLane(2);
      if (k === 'k') releaseRhythmLane(3);
    });

    document.querySelectorAll('.dpad-btn').forEach(btn => {
      const dir = btn.dataset.dir;
      btn.addEventListener('pointerdown', e => { e.preventDefault(); gameState.keys[dir] = true; });
      btn.addEventListener('pointerup', () => gameState.keys[dir] = false);
      btn.addEventListener('pointerleave', () => gameState.keys[dir] = false);
    });

    document.getElementById('btn-interact-mobile').addEventListener('click', () => { if (gameState.activeInteractable) triggerInteractable(gameState.activeInteractable); });
    npcPrompt.addEventListener('click', () => { if (gameState.activeInteractable) triggerInteractable(gameState.activeInteractable); });
    document.getElementById('btn-bgm').addEventListener('click', () => { const on = sound.toggleBGM(); document.getElementById('bgm-icon').textContent = on ? '🔊 配樂' : '🔇 配樂'; });
    document.getElementById('btn-bgm-mobile').addEventListener('click', () => { const on = sound.toggleBGM(); document.getElementById('btn-bgm-mobile').textContent = on ? '🔊' : '🔇'; });
    document.getElementById('btn-help').addEventListener('click', () => document.getElementById('help-modal').classList.remove('hidden'));
    document.getElementById('btn-start-game').addEventListener('click', () => { sound.init(); document.getElementById('help-modal').classList.add('hidden'); });

    window.addEventListener('resize', () => {
      camera.aspect = threeHost.clientWidth / threeHost.clientHeight;
      camera.updateProjectionMatrix();
      renderer.setSize(threeHost.clientWidth, threeHost.clientHeight);
      if (!gatherModal.classList.contains('hidden')) resizeRhythmCanvas();
    });

    const clock = new THREE.Clock();
    const tempVec = new THREE.Vector3();

    function animate() {
      requestAnimationFrame(animate);
      const dt = Math.min(0.05, clock.getDelta());
      const elapsed = clock.getElapsedTime();

      if (!anyModalOpen() && !gameState.encounterTransitioning) {
        const moveSpeed = 7.8 * dt;
        let dx = 0, dz = 0;

        if (gameState.keys['w'] || gameState.keys['arrowup'] || gameState.keys['up']) dz -= 1;
        if (gameState.keys['s'] || gameState.keys['arrowdown'] || gameState.keys['down']) dz += 1;
        if (gameState.keys['a'] || gameState.keys['arrowleft'] || gameState.keys['left']) dx -= 1;
        if (gameState.keys['d'] || gameState.keys['arrowright'] || gameState.keys['right']) dx += 1;

        if (dx !== 0 || dz !== 0) {
          gameState.targetPos = null;
          waypointRing.visible = false;
          const len = Math.hypot(dx, dz);
          const inputX = dx / len, inputZ = dz / len;
          const worldDx = inputX * Math.cos(camYaw) + inputZ * Math.sin(camYaw);
          const worldDz = -inputX * Math.sin(camYaw) + inputZ * Math.cos(camYaw);
          gameState.playerPos.x = Math.max(-24, Math.min(24, gameState.playerPos.x + worldDx * moveSpeed));
          gameState.playerPos.z = Math.max(-24, Math.min(24, gameState.playerPos.z + worldDz * moveSpeed));
          playerGroup.rotation.y = Math.atan2(worldDx, worldDz);
        } else if (gameState.targetPos) {
          const tx = gameState.targetPos.x - gameState.playerPos.x;
          const tz = gameState.targetPos.z - gameState.playerPos.z;
          const dist = Math.hypot(tx, tz);
          if (dist > 0.22) {
            gameState.playerPos.x += (tx / dist) * moveSpeed;
            gameState.playerPos.z += (tz / dist) * moveSpeed;
            playerGroup.rotation.y = Math.atan2(tx, tz);
          } else {
            gameState.targetPos = null;
            waypointRing.visible = false;
          }
        }
      }

      playerGroup.position.set(gameState.playerPos.x, 0, gameState.playerPos.z);

      if (gameState.castAnimTimer > 0) {
        gameState.castAnimTimer -= dt;
        staffGroup.position.y = 1.65 + Math.sin(elapsed * 22) * 0.14;
        staffGroup.rotation.z = 0;
        staffCrystal.rotation.y += dt * 12;
      } else if (gameState.slashAnimTimer > 0) {
        gameState.slashAnimTimer -= dt;
        staffGroup.rotation.x = Math.sin((0.28 - gameState.slashAnimTimer) * 18) * 1.1;
        staffGroup.rotation.z = -0.55;
      } else {
        staffGroup.position.y = 1.25 + Math.sin(elapsed * 3) * 0.05;
        staffGroup.rotation.x = 0;
        staffGroup.rotation.z = -0.18;
        staffCrystal.rotation.y += dt * 2.5;
      }
      mageAuraRing.rotation.z = elapsed * 0.8;

      if (familiarOrb1.visible) {
        familiarOrb1.position.set(Math.cos(elapsed * 2.4) * 1.15, 1.7 + Math.sin(elapsed * 4) * 0.15, Math.sin(elapsed * 2.4) * 1.15);
        familiarOrb1.rotation.y = elapsed * 3;
      }
      if (familiarOrb2.visible) {
        familiarOrb2.position.set(Math.cos(elapsed * 2.4 + Math.PI) * 1.15, 1.7 + Math.cos(elapsed * 4) * 0.15, Math.sin(elapsed * 2.4 + Math.PI) * 1.15);
        familiarOrb2.rotation.y = -elapsed * 3;
      }

      // Overworld Normal Attack Projectiles -> Hit Monsters OR Slashable Crystal Veins!
      for (let i = arcaneSlashes.length - 1; i >= 0; i--) {
        const sl = arcaneSlashes[i];
        sl.life -= dt;
        sl.mesh.position.x += sl.vx * dt;
        sl.mesh.position.z += sl.vz * dt;
        sl.mesh.rotation.y += dt * 16;

        let triggeredBattle = false;
        for (const ent of worldEntities) {
          if (ent.kind === 'monster' && ent.ref.respawnTimer <= 0 && !sl.hitIds.has(ent.ref.id)) {
            const hitRad = ent.ref.isBoss ? 2.1 : 1.45;
            if (Math.hypot(ent.x - sl.mesh.position.x, ent.z - sl.mesh.position.z) <= hitRad) {
              sl.hitIds.add(ent.ref.id);
              spawnFloating3DDamage(ent.x, 2.2, ent.z, `-${sl.dmg} 音刃`, sl.step === 3);
              triggerBattleEncounterTransition(ent.ref, sl.dmg);
              triggeredBattle = true;
              break;
            }
          } else if (ent.kind === 'vein' && ent.ref.respawnTimer <= 0 && !sl.hitIds.has(ent.ref.id)) {
            if (Math.hypot(ent.x - sl.mesh.position.x, ent.z - sl.mesh.position.z) <= 1.6) {
              sl.hitIds.add(ent.ref.id);
              ent.ref.hp -= 1;
              sound.playForgeSFX();
              spawnFloating3DDamage(ent.x, 1.8, ent.z, '⛏️ 劈開礦脈!', false);
              if (ent.ref.hp <= 0) {
                ent.ref.respawnTimer = 25;
                ent.ref.hp = ent.ref.maxHp;
                gameState.materials.ore += 2;
                gameState.materials.wood += 1;
                gameState.materials.string += 1;
                if (gameState.currentBiome === 'ch2') gameState.materials.thunder += 1;
                addMana(12);
                updateHUD();
                showToast(`⛏️ 劈開【${ent.ref.name}】！獲得 🪨礦石+2 🪵古木+1 ✨琴弦+1${gameState.currentBiome === 'ch2' ? ' ⚡雷霆石+1' : ''}！`);
              }
              build3DBiome(gameState.currentBiome, true);
              break;
            }
          }
        }

        if (triggeredBattle) break;
        if (sl.life <= 0) {
          scene.remove(sl.mesh);
          arcaneSlashes.splice(i, 1);
        }
      }

      // Respawn Monsters & Crystal Veins
      let needsRebuild = false;
      (biomeMonstersMap[gameState.currentBiome] || []).forEach(m => {
        if (m.respawnTimer > 0) {
          m.respawnTimer -= dt;
          if (m.respawnTimer <= 0) { m.respawnTimer = 0; needsRebuild = true; }
        }
      });
      (biomeVeinsMap[gameState.currentBiome] || []).forEach(v => {
        if (v.respawnTimer > 0) {
          v.respawnTimer -= dt;
          if (v.respawnTimer <= 0) { v.respawnTimer = 0; needsRebuild = true; }
        }
      });
      if (needsRebuild) build3DBiome(gameState.currentBiome, true);

      let closestEnt = null, minDist = 4.6;
      worldEntities.forEach(ent => {
        if ((ent.kind === 'monster' || ent.kind === 'vein') && ent.ref.respawnTimer > 0) return;
        if (ent.kind === 'monster') {
          if (!anyModalOpen() && !gameState.encounterTransitioning) {
            ent.ref.patrolAngle += dt * 0.7;
            ent.x = ent.ref.homeX + Math.cos(ent.ref.patrolAngle) * ent.ref.patrolRadius;
            ent.z = ent.ref.homeZ + Math.sin(ent.ref.patrolAngle) * ent.ref.patrolRadius;
            ent.ref.x = ent.x;
            ent.ref.z = ent.z;
          }
          ent.mesh.position.set(ent.x, Math.sin(elapsed * 2.5 + ent.x) * 0.12, ent.z);
          ent.mesh.children[0].rotation.y = elapsed * 1.1;
          const hpBar = ent.labelEl && ent.labelEl.querySelector('.monster-tag-hp');
          if (hpBar) hpBar.style.width = `${Math.max(0, Math.round((ent.ref.hp / ent.ref.maxHp) * 100))}%`;
        } else if (ent.kind === 'npc' && ent.ref.portalColor) {
          ent.mesh.children[0].rotation.z = elapsed * 1.4;
        }

        const d = Math.hypot(gameState.playerPos.x - ent.x, gameState.playerPos.z - ent.z);
        if (d < minDist) { minDist = d; closestEnt = ent; }

        if (ent.labelEl) {
          tempVec.set(ent.x, ent.kind === 'monster' && ent.ref.isBoss ? 3.8 : 2.95, ent.z);
          tempVec.project(camera);
          if (tempVec.z > 1) {
            ent.labelEl.style.display = 'none';
          } else {
            ent.labelEl.style.display = 'block';
            const sx = (tempVec.x * 0.5 + 0.5) * threeHost.clientWidth;
            const sy = (-tempVec.y * 0.5 + 0.5) * threeHost.clientHeight;
            ent.labelEl.style.left = `${sx}px`;
            ent.labelEl.style.top = `${sy}px`;
          }
        }
      });

      gameState.activeInteractable = closestEnt;
      if (closestEnt && !anyModalOpen() && !gameState.encounterTransitioning) {
        npcPrompt.classList.remove('hidden');
        if (closestEnt.kind === 'monster') {
          npcPromptText.textContent = `按 [空白鍵/J] 普攻斬擊開戰，或 [E] 對決「${closestEnt.ref.name}」`;
        } else if (closestEnt.kind === 'chest') {
          npcPromptText.textContent = closestEnt.ref.opened ? '💎 寶箱已開啟' : `按 [E] 解鎖「${closestEnt.ref.name}」`;
        } else if (closestEnt.kind === 'vein') {
          npcPromptText.textContent = `按 [空白鍵/J] 揮動音刃劈開「${closestEnt.ref.name}」`;
        } else {
          npcPromptText.textContent = `按 [E] 與「${closestEnt.ref.name}」互動`;
        }
      } else {
        npcPrompt.classList.add('hidden');
      }

      for (let i = shockwaveMeshes.length - 1; i >= 0; i--) {
        const sw = shockwaveMeshes[i];
        sw.scale += dt * 16;
        sw.alpha -= dt * 1.3;
        sw.mesh.scale.set(sw.scale, sw.scale, 1);
        sw.mesh.material.opacity = Math.max(0, sw.alpha);
        if (sw.alpha <= 0) { scene.remove(sw.mesh); shockwaveMeshes.splice(i, 1); }
      }

      envAnimItems.forEach(item => {
        if (item.type === 'sway') {
          item.mesh.rotation.z = Math.sin(elapsed * 1.6 + item.phase) * 0.06;
          item.mesh.rotation.x = Math.cos(elapsed * 1.3 + item.phase) * 0.04;
        } else if (item.type === 'spinFloat') {
          item.mesh.rotation.y = elapsed * item.speed;
          item.mesh.position.y = item.baseY + Math.sin(elapsed * 2.4) * 0.22;
        }
      });

      if (skyRingGroup) {
        skyRingGroup.children[0].rotation.z = elapsed * 0.14;
        skyRingGroup.children[1].rotation.z = -elapsed * 0.22;
      }

      if (ambientParticles) {
        const posArr = ambientParticles.geometry.attributes.position.array;
        const isSnow = gameState.currentBiome === 'ch3';
        for (let i = 0; i < posArr.length; i += 3) {
          if (isSnow) {
            posArr[i + 1] -= dt * 1.4;
            posArr[i] += Math.sin(elapsed + i) * dt * 0.4;
            if (posArr[i + 1] < 0.2) posArr[i + 1] = 11.5;
          } else {
            posArr[i + 1] += Math.sin(elapsed * 1.8 + i) * dt * 0.45;
            posArr[i] += Math.cos(elapsed * 1.2 + i) * dt * 0.35;
          }
        }
        ambientParticles.geometry.attributes.position.needsUpdate = true;
      }

      if (gameState.encounterTransitioning && gameState.encounterCamTarget) {
        const midX = (gameState.playerPos.x + gameState.encounterCamTarget.x) * 0.5;
        const midZ = (gameState.playerPos.z + gameState.encounterCamTarget.z) * 0.5;
        const zoomDist = 8.5;
        camera.position.lerp(
          new THREE.Vector3(midX + zoomDist * Math.sin(camYaw) * 0.6, 5.2, midZ + zoomDist * Math.cos(camYaw) * 0.6),
          0.16
        );
        camera.lookAt(midX, 1.3, midZ);
      } else {
        const targetCamX = gameState.playerPos.x + camDist * Math.sin(camYaw) * Math.cos(camPitch);
        const targetCamY = camDist * Math.sin(camPitch);
        const targetCamZ = gameState.playerPos.z + camDist * Math.cos(camYaw) * Math.cos(camPitch);
        camera.position.lerp(new THREE.Vector3(targetCamX, targetCamY, targetCamZ), 0.14);
        camera.lookAt(gameState.playerPos.x, 1.2, gameState.playerPos.z);
      }

      drawMiniRadar();
      renderer.render(scene, camera);
    }

    loadGameProgress();
    bindSquareSlotDragEvents();
    build3DBiome(gameState.currentBiome, false);
    updateHUD();
    window.onload = function() {
      animate();
    };
