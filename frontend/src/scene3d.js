import * as THREE from 'three';

function createSoftCircleTexture(innerColor, outerColor, size = 128) {
  const c = document.createElement('canvas');
  c.width = size;
  c.height = size;
  const ctx = c.getContext('2d');
  const g = ctx.createRadialGradient(size / 2, size / 2, 0, size / 2, size / 2, size / 2);
  g.addColorStop(0, innerColor);
  g.addColorStop(0.45, outerColor);
  g.addColorStop(1, 'rgba(255, 255, 255, 0)');
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, size, size);
  const tex = new THREE.CanvasTexture(c);
  tex.needsUpdate = true;
  return tex;
}

function createSkyTexture() {
  const c = document.createElement('canvas');
  c.width = 16;
  c.height = 512;
  const ctx = c.getContext('2d');
  const g = ctx.createLinearGradient(0, 0, 0, 512);
  g.addColorStop(0, '#c6d6e6');
  g.addColorStop(0.42, '#dde7f1');
  g.addColorStop(0.75, '#eef3f8');
  g.addColorStop(1, '#dce6f0');
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, 16, 512);
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  return tex;
}

export async function initWinterScene(canvas) {
  const state = {
    fogDensity: 0.024,
    targetFogDensity: 0.024,
    trainSpeed: 0.026,
    targetTrainSpeed: 0.026,
    pointerNdc: new THREE.Vector2(0, 0),
    smoothNdc: new THREE.Vector2(0, 0),
    destroyed: false,
  };

  // Global mouse-follow CSS sheen tracking even if WebGL isn't active
  const onPointerMove = (e) => {
    const nx = (e.clientX / Math.max(1, window.innerWidth)) * 2 - 1;
    const ny = -((e.clientY / Math.max(1, window.innerHeight)) * 2 - 1);
    state.pointerNdc.set(nx, ny);
    document.documentElement.style.setProperty('--mx', `${(e.clientX / Math.max(1, window.innerWidth)) * 100}%`);
    document.documentElement.style.setProperty('--my', `${(e.clientY / Math.max(1, window.innerHeight)) * 100}%`);
  };
  window.addEventListener('pointermove', onPointerMove, { passive: true });

  if (!canvas) {
    return {
      setFogState() {},
      destroy() {
        window.removeEventListener('pointermove', onPointerMove);
      },
    };
  }

  let renderer;
  try {
    renderer = new THREE.WebGLRenderer({
      canvas,
      antialias: true,
      alpha: false,
      powerPreference: 'high-performance',
    });
  } catch {
    return {
      setFogState() {},
      destroy() {
        window.removeEventListener('pointermove', onPointerMove);
      },
    };
  }

  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.setSize(window.innerWidth, window.innerHeight);
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.08;

  const scene = new THREE.Scene();
  scene.background = createSkyTexture();
  const fog = new THREE.FogExp2(0xd8e4ef, state.fogDensity);
  scene.fog = fog;

  const camera = new THREE.PerspectiveCamera(46, window.innerWidth / Math.max(1, window.innerHeight), 0.1, 220);
  const baseCamPos = new THREE.Vector3(0, 5.2, 21);
  camera.position.copy(baseCamPos);
  camera.lookAt(0, 2.0, -18);

  // Soft cool winter lighting + warm horizon glow
  const hemi = new THREE.HemisphereLight(0xf6fbff, 0x9eb2c6, 1.35);
  scene.add(hemi);

  const sun = new THREE.DirectionalLight(0xfff5e8, 1.35);
  sun.position.set(18, 22, -24);
  scene.add(sun);

  const rim = new THREE.DirectionalLight(0xbcd7f7, 0.6);
  rim.position.set(-16, 10, 14);
  scene.add(rim);

  // Snow valley terrain with gentle hills left & right of track corridor
  const groundGeo = new THREE.PlaneGeometry(170, 170, 72, 72);
  groundGeo.rotateX(-Math.PI / 2);
  const posAttr = groundGeo.attributes.position;
  for (let i = 0; i < posAttr.count; i++) {
    const x = posAttr.getX(i);
    const z = posAttr.getZ(i);
    const corridorDist = Math.max(0, Math.abs(x - Math.sin(z * 0.04) * 3.5) - 2.8);
    const valleySlope = Math.pow(Math.min(corridorDist / 18, 2.5), 1.45) * 3.2;
    const ridgeNoise =
      Math.sin(x * 0.14 + z * 0.08) * 1.1 +
      Math.cos(x * 0.28 - z * 0.16) * 0.55 +
      Math.sin(z * 0.05) * 0.4;
    const y = valleySlope + ridgeNoise * Math.min(1, corridorDist / 7);
    posAttr.setY(i, Math.max(-0.4, y));
  }
  groundGeo.computeVertexNormals();
  const groundMat = new THREE.MeshStandardMaterial({
    color: 0xf1f6fc,
    roughness: 0.92,
    metalness: 0.02,
  });
  const ground = new THREE.Mesh(groundGeo, groundMat);
  ground.position.set(0, -1.6, -32);
  scene.add(ground);

  // Distant winter mountain silhouettes
  const mountainMat = new THREE.MeshStandardMaterial({
    color: 0xb7c9db,
    roughness: 0.96,
    metalness: 0.0,
  });
  [
    { x: -38, y: 12, z: -72, r: 30, h: 30 },
    { x: 42, y: 14, z: -78, r: 34, h: 34 },
    { x: -12, y: 9, z: -92, r: 38, h: 26 },
    { x: 18, y: 10, z: -88, r: 32, h: 28 },
  ].forEach((m) => {
    const geo = new THREE.ConeGeometry(m.r, m.h, 7);
    const mesh = new THREE.Mesh(geo, mountainMat);
    mesh.position.set(m.x, m.y - 2, m.z);
    mesh.rotation.y = m.x * 0.1;
    scene.add(mesh);
  });

  // Curved railway spline receding into mist
  const curvePts = [];
  for (let z = 24; z >= -95; z -= 6) {
    const x = Math.sin(z * 0.04) * 3.5;
    curvePts.push(new THREE.Vector3(x, -1.42, z));
  }
  const railCurve = new THREE.CatmullRomCurve3(curvePts);

  // Steel rails + snow-dusted sleepers
  const railMat = new THREE.MeshStandardMaterial({ color: 0x5c7086, metalness: 0.55, roughness: 0.45 });
  const sleeperMat = new THREE.MeshStandardMaterial({ color: 0x9aaec2, roughness: 0.9 });
  [-0.56, 0.56].forEach((offset) => {
    const pts = railCurve.getPoints(110).map((p, idx, arr) => {
      const next = arr[Math.min(arr.length - 1, idx + 1)];
      const tan = new THREE.Vector3().subVectors(next, p).normalize();
      const perp = new THREE.Vector3(-tan.z, 0, tan.x);
      return p.clone().addScaledVector(perp, offset);
    });
    const railPath = new THREE.CatmullRomCurve3(pts);
    const tubeGeo = new THREE.TubeGeometry(railPath, 100, 0.055, 6, false);
    scene.add(new THREE.Mesh(tubeGeo, railMat));
  });

  const sleeperGeo = new THREE.BoxGeometry(1.75, 0.08, 0.22);
  const sleeperCount = 120;
  const sleepers = new THREE.InstancedMesh(sleeperGeo, sleeperMat, sleeperCount);
  const dummy = new THREE.Object3D();
  for (let i = 0; i < sleeperCount; i++) {
    const u = i / (sleeperCount - 1);
    const pt = railCurve.getPointAt(u);
    const tan = railCurve.getTangentAt(u);
    dummy.position.copy(pt).add(new THREE.Vector3(0, -0.05, 0));
    dummy.rotation.set(0, Math.atan2(tan.x, tan.z), 0);
    dummy.updateMatrix();
    sleepers.setMatrixAt(i, dummy.matrix);
  }
  scene.add(sleepers);

  // Snow-covered winter pine forest flanking both sides (mirroring reference image)
  const treeCount = 140;
  const pineLowerGeo = new THREE.ConeGeometry(1.45, 4.4, 7);
  const pineUpperGeo = new THREE.ConeGeometry(1.05, 3.2, 7);
  const pineMat = new THREE.MeshStandardMaterial({ color: 0x5c768e, roughness: 0.92 });
  const pineSnowMat = new THREE.MeshStandardMaterial({ color: 0xeaf2f9, roughness: 0.85 });

  const pinesLower = new THREE.InstancedMesh(pineLowerGeo, pineMat, treeCount);
  const pinesUpper = new THREE.InstancedMesh(pineUpperGeo, pineSnowMat, treeCount);
  for (let i = 0; i < treeCount; i++) {
    const side = i % 2 === 0 ? -1 : 1;
    const z = 14 - Math.random() * 98;
    const trackX = Math.sin(z * 0.04) * 3.5;
    const spread = 6.5 + Math.pow(Math.random(), 0.75) * 30;
    const x = trackX + side * spread;
    const corridorDist = Math.max(0, Math.abs(x - trackX) - 2.8);
    const approxY = Math.pow(Math.min(corridorDist / 18, 2.5), 1.45) * 3.2 - 1.5;
    const s = 0.7 + Math.random() * 1.15;

    dummy.position.set(x, approxY + 1.8 * s, z);
    dummy.scale.set(s, s, s);
    dummy.rotation.set(0, Math.random() * Math.PI, 0);
    dummy.updateMatrix();
    pinesLower.setMatrixAt(i, dummy.matrix);

    dummy.position.set(x, approxY + 3.05 * s, z);
    dummy.scale.set(s * 0.92, s * 0.82, s * 0.92);
    dummy.updateMatrix();
    pinesUpper.setMatrixAt(i, dummy.matrix);
  }
  scene.add(pinesLower, pinesUpper);

  // 3D Winter Express Train moving along railCurve with headlight glow
  const trainGroup = new THREE.Group();
  const coachBodyMat = new THREE.MeshStandardMaterial({
    color: 0xf7fbff,
    roughness: 0.28,
    metalness: 0.18,
  });
  const blueStripeMat = new THREE.MeshStandardMaterial({
    color: 0x3b5bdb,
    roughness: 0.3,
    metalness: 0.25,
  });
  const windowGlowMat = new THREE.MeshBasicMaterial({ color: 0xffe4a3 });

  const coaches = [];
  for (let c = 0; c < 4; c++) {
    const cg = new THREE.Group();
    const body = new THREE.Mesh(new THREE.BoxGeometry(0.92, 0.95, 2.85), coachBodyMat);
    body.position.y = 0.62;
    cg.add(body);

    const stripe = new THREE.Mesh(new THREE.BoxGeometry(0.95, 0.18, 2.88), blueStripeMat);
    stripe.position.y = 0.5;
    cg.add(stripe);

    const winStrip = new THREE.Mesh(new THREE.BoxGeometry(0.94, 0.2, 2.3), windowGlowMat);
    winStrip.position.y = 0.78;
    cg.add(winStrip);

    if (c === 0) {
      const nose = new THREE.Mesh(new THREE.ConeGeometry(0.46, 0.95, 10), coachBodyMat);
      nose.rotation.x = Math.PI / 2;
      nose.position.set(0, 0.52, 1.85);
      cg.add(nose);

      const headlight = new THREE.PointLight(0xfff1c4, 3.2, 14);
      headlight.position.set(0, 0.65, 2.35);
      cg.add(headlight);

      const beamSprite = new THREE.Sprite(
        new THREE.SpriteMaterial({
          map: createSoftCircleTexture('rgba(255,244,205,0.9)', 'rgba(219,234,254,0.22)'),
          transparent: true,
          depthWrite: false,
          blending: THREE.AdditiveBlending,
        })
      );
      beamSprite.scale.set(2.4, 2.4, 1);
      beamSprite.position.set(0, 0.6, 2.4);
      cg.add(beamSprite);
    }
    trainGroup.add(cg);
    coaches.push(cg);
  }
  scene.add(trainGroup);

  // Volumetric slow-drifting valley mist sprites
  const mistTex = createSoftCircleTexture('rgba(244, 248, 253, 0.52)', 'rgba(220, 232, 244, 0.16)', 256);
  const mistSprites = [];
  for (let i = 0; i < 18; i++) {
    const sp = new THREE.Sprite(
      new THREE.SpriteMaterial({
        map: mistTex,
        transparent: true,
        opacity: 0.34,
        depthWrite: false,
      })
    );
    const baseX = (Math.random() - 0.5) * 36;
    const baseY = 0.6 + Math.random() * 5.2;
    const baseZ = -4 - Math.random() * 55;
    sp.position.set(baseX, baseY, baseZ);
    const w = 14 + Math.random() * 14;
    sp.scale.set(w, w * 0.48, 1);
    sp.userData = { baseX, speed: 0.18 + Math.random() * 0.25, phase: Math.random() * Math.PI * 2 };
    scene.add(sp);
    mistSprites.push(sp);
  }

  // Rapier physics world + pointer collider + dynamic falling snowflakes
  let rapierWorld = null;
  let pointerBody = null;
  const snowPhysicsBodies = [];
  const PHYSICS_SNOW_COUNT = 190;

  try {
    const RAPIER = (await import('@dimforge/rapier3d-compat')).default;
    await RAPIER.init();
    if (state.destroyed) return { setFogState() {}, destroy() {} };

    rapierWorld = new RAPIER.World({ x: 0, y: -0.95, z: 0 });
    pointerBody = rapierWorld.createRigidBody(
      RAPIER.RigidBodyDesc.kinematicPositionBased().setTranslation(0, 3, 12)
    );
    rapierWorld.createCollider(RAPIER.ColliderDesc.ball(2.2).setRestitution(0.75), pointerBody);

    for (let i = 0; i < PHYSICS_SNOW_COUNT; i++) {
      const rbDesc = RAPIER.RigidBodyDesc.dynamic()
        .setTranslation((Math.random() - 0.5) * 34, 1 + Math.random() * 15, -6 + Math.random() * 24)
        .setLinearDamping(1.85);
      const rb = rapierWorld.createRigidBody(rbDesc);
      rapierWorld.createCollider(
        RAPIER.ColliderDesc.ball(0.08).setMass(0.05).setRestitution(0.4),
        rb
      );
      snowPhysicsBodies.push({
        rb,
        phase: Math.random() * Math.PI * 2,
      });
    }
  } catch {
    // Graceful non-WASM animation fallback below
  }

  // Rendered 3D snowflakes (first PHYSICS_SNOW_COUNT synced from Rapier, remaining ambient)
  const TOTAL_SNOW = 620;
  const snowPositions = new Float32Array(TOTAL_SNOW * 3);
  const ambientMeta = [];
  for (let i = 0; i < TOTAL_SNOW; i++) {
    const x = (Math.random() - 0.5) * 40;
    const y = Math.random() * 16;
    const z = -22 + Math.random() * 40;
    snowPositions[i * 3] = x;
    snowPositions[i * 3 + 1] = y;
    snowPositions[i * 3 + 2] = z;
    ambientMeta.push({ speed: 0.45 + Math.random() * 0.65, phase: Math.random() * Math.PI * 2 });
  }
  const snowGeo = new THREE.BufferGeometry();
  snowGeo.setAttribute('position', new THREE.BufferAttribute(snowPositions, 3));
  const snowMat = new THREE.PointsMaterial({
    size: 0.24,
    map: createSoftCircleTexture('rgba(255,255,255,0.95)', 'rgba(235,245,255,0.45)', 64),
    transparent: true,
    opacity: 0.85,
    depthWrite: false,
    blending: THREE.NormalBlending,
  });
  const snowPoints = new THREE.Points(snowGeo, snowMat);
  scene.add(snowPoints);

  const onResize = () => {
    if (state.destroyed) return;
    camera.aspect = window.innerWidth / Math.max(1, window.innerHeight);
    camera.updateProjectionMatrix();
    renderer.setSize(window.innerWidth, window.innerHeight);
  };
  window.addEventListener('resize', onResize, { passive: true });

  let trainProgress = 0.25;
  let lastTime = performance.now();
  let rafId = 0;

  const animate = (nowMs) => {
    if (state.destroyed) return;
    rafId = requestAnimationFrame(animate);

    const dt = Math.min(0.05, Math.max(0.001, (nowMs - lastTime) / 1000));
    lastTime = nowMs;
    const elapsed = nowMs * 0.001;

    // Smoothly interpolate fog, train speed & pointer parallax
    state.smoothNdc.lerp(state.pointerNdc, 0.06);
    fog.density += (state.targetFogDensity - fog.density) * 0.04;
    state.trainSpeed += (state.targetTrainSpeed - state.trainSpeed) * 0.05;

    // Mouse-follow parallax camera movement
    camera.position.x = baseCamPos.x + state.smoothNdc.x * 2.1;
    camera.position.y = baseCamPos.y + state.smoothNdc.y * 0.95;
    camera.lookAt(state.smoothNdc.x * 0.9, 2.0 + state.smoothNdc.y * 0.45, -18);

    // Move background express train along curved rails
    trainProgress = (trainProgress + dt * state.trainSpeed) % 1;
    const uHead = (0.94 - trainProgress * 0.88 + 1) % 1;
    coaches.forEach((cg, idx) => {
      const u = Math.max(0.01, Math.min(0.99, uHead + idx * 0.028));
      const p = railCurve.getPointAt(u);
      const t = railCurve.getTangentAt(u).negate();
      cg.position.copy(p);
      cg.lookAt(p.clone().add(t));
    });

    // Drift mist wisps softly across the mountain valley
    for (const sp of mistSprites) {
      const { baseX, speed, phase } = sp.userData;
      sp.position.x = baseX + Math.sin(elapsed * speed + phase) * 3.8 + state.smoothNdc.x * 1.1;
    }

    // Step Rapier physics world & pointer wind-wake interaction
    if (rapierWorld && pointerBody) {
      const px = state.smoothNdc.x * 14;
      const py = 4.2 + state.smoothNdc.y * 5.2;
      const pz = 10.5;
      pointerBody.setNextKinematicTranslation({ x: px, y: py, z: pz });

      for (let i = 0; i < snowPhysicsBodies.length; i++) {
        const { rb, phase } = snowPhysicsBodies[i];
        const pos = rb.translation();
        // Gentle winter wind breeze
        const windX = Math.sin(elapsed * 0.65 + phase) * 0.008;
        const dx = pos.x - px;
        const dy = pos.y - py;
        const dz = pos.z - pz;
        const distSq = dx * dx + dy * dy + dz * dz;
        if (distSq < 18 && distSq > 0.05) {
          const strength = 0.035 / distSq;
          rb.applyImpulse({ x: dx * strength + windX, y: (dy + 0.4) * strength, z: dz * strength * 0.4 }, true);
        } else {
          rb.applyImpulse({ x: windX, y: 0, z: 0 }, true);
        }

        if (pos.y < -1.8) {
          rb.setTranslation(
            { x: (Math.random() - 0.5) * 34, y: 12 + Math.random() * 4, z: -6 + Math.random() * 24 },
            true
          );
          rb.setLinvel({ x: (Math.random() - 0.5) * 0.3, y: -0.25, z: 0 }, true);
        }
      }

      rapierWorld.timestep = dt;
      rapierWorld.step();

      for (let i = 0; i < snowPhysicsBodies.length; i++) {
        const t = snowPhysicsBodies[i].rb.translation();
        snowPositions[i * 3] = t.x;
        snowPositions[i * 3 + 1] = t.y;
        snowPositions[i * 3 + 2] = t.z;
      }
    }

    // Update ambient snowflakes (and all flakes if Rapier didn't initialize)
    const startIdx = rapierWorld ? snowPhysicsBodies.length : 0;
    for (let i = startIdx; i < TOTAL_SNOW; i++) {
      const m = ambientMeta[i];
      let y = snowPositions[i * 3 + 1] - dt * m.speed;
      let x = snowPositions[i * 3] + Math.sin(elapsed * 0.7 + m.phase) * dt * 0.35;
      if (y < -1.8) {
        y = 14 + Math.random() * 3;
        x = (Math.random() - 0.5) * 40;
      }
      snowPositions[i * 3] = x;
      snowPositions[i * 3 + 1] = y;
    }
    snowGeo.attributes.position.needsUpdate = true;

    renderer.render(scene, camera);
  };

  rafId = requestAnimationFrame(animate);

  return {
    setFogState({ density = 0.024, delayMin = 30, broken = false } = {}) {
      state.targetFogDensity = Math.max(0.012, Math.min(0.042, density));
      state.targetTrainSpeed = broken ? 0.012 : Math.max(0.016, 0.034 - delayMin * 0.00012);
    },
    destroy() {
      state.destroyed = true;
      cancelAnimationFrame(rafId);
      window.removeEventListener('pointermove', onPointerMove);
      window.removeEventListener('resize', onResize);
      renderer.dispose();
    },
  };
}
