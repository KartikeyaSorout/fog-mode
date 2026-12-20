import * as THREE from 'three';
import winterBgUrl from './assets/winter-forest-bg.jpg';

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

export async function initWinterScene(canvas) {
  const state = {
    mistOpacity: 0.24,
    targetMistOpacity: 0.24,
    pointerNdc: new THREE.Vector2(0, 0),
    smoothNdc: new THREE.Vector2(0, 0),
    destroyed: false,
  };

  // Apply immediate CSS fallback backdrop matching user reference image
  if (canvas) {
    canvas.style.backgroundImage = `url("${winterBgUrl}")`;
    canvas.style.backgroundSize = 'cover';
    canvas.style.backgroundPosition = 'center center';
  }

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
      alpha: true,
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

  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(42, window.innerWidth / Math.max(1, window.innerHeight), 0.1, 100);
  const baseCamPos = new THREE.Vector3(0, 0, 16);
  camera.position.copy(baseCamPos);
  camera.lookAt(0, 0, 0);

  // Render the exact winter forest & curved railway artwork as a depth-parallax WebGL plane
  const bgGroup = new THREE.Group();
  const loader = new THREE.TextureLoader();
  let bgMesh = null;
  let imgAspect = 16 / 9;

  const fitBackdropPlane = () => {
    if (!bgMesh) return;
    const dist = 28; // plane at z = -12, camera at z = 16
    const visH = 2 * Math.tan(THREE.MathUtils.degToRad(camera.fov / 2)) * dist;
    const visW = visH * camera.aspect;
    // Slight overscale (1.09) so mouse-follow parallax never exposes canvas edges
    const coverScale = 1.09;
    let w = visW * coverScale;
    let h = w / imgAspect;
    if (h < visH * coverScale) {
      h = visH * coverScale;
      w = h * imgAspect;
    }
    bgMesh.scale.set(w, h, 1);
  };

  loader.load(winterBgUrl, (tex) => {
    if (state.destroyed) return;
    tex.colorSpace = THREE.SRGBColorSpace;
    tex.minFilter = THREE.LinearFilter;
    imgAspect = (tex.image?.width || 16) / (tex.image?.height || 9);
    const mat = new THREE.MeshBasicMaterial({ map: tex });
    bgMesh = new THREE.Mesh(new THREE.PlaneGeometry(1, 1), mat);
    bgMesh.position.set(0, 0, -12);
    bgGroup.add(bgMesh);
    fitBackdropPlane();
  });
  scene.add(bgGroup);

  // Layered drifting mist wisps drifting lazily above the snow-covered curve & pines
  const mistTex = createSoftCircleTexture('rgba(246, 250, 255, 0.45)', 'rgba(224, 236, 248, 0.14)', 256);
  const mistSprites = [];
  for (let i = 0; i < 14; i++) {
    const sp = new THREE.Sprite(
      new THREE.SpriteMaterial({
        map: mistTex,
        transparent: true,
        opacity: state.mistOpacity,
        depthWrite: false,
      })
    );
    const baseX = (Math.random() - 0.5) * 24;
    const baseY = -3.8 + Math.random() * 7.2;
    const baseZ = -4 + Math.random() * 7;
    sp.position.set(baseX, baseY, baseZ);
    const w = 10 + Math.random() * 11;
    sp.scale.set(w, w * 0.42, 1);
    sp.userData = { baseX, speed: 0.14 + Math.random() * 0.2, phase: Math.random() * Math.PI * 2 };
    scene.add(sp);
    mistSprites.push(sp);
  }

  // Rapier physics world + pointer wind wake + slow falling snow crystals
  let rapierWorld = null;
  let pointerBody = null;
  const snowPhysicsBodies = [];
  const PHYSICS_SNOW_COUNT = 200;

  try {
    const RAPIER = (await import('@dimforge/rapier3d-compat')).default;
    await RAPIER.init();
    if (state.destroyed) return { setFogState() {}, destroy() {} };

    rapierWorld = new RAPIER.World({ x: 0, y: -0.78, z: 0 });
    pointerBody = rapierWorld.createRigidBody(
      RAPIER.RigidBodyDesc.kinematicPositionBased().setTranslation(0, 0, 5)
    );
    rapierWorld.createCollider(RAPIER.ColliderDesc.ball(2.1).setRestitution(0.75), pointerBody);

    for (let i = 0; i < PHYSICS_SNOW_COUNT; i++) {
      const rbDesc = RAPIER.RigidBodyDesc.dynamic()
        .setTranslation((Math.random() - 0.5) * 24, -7 + Math.random() * 16, 1 + Math.random() * 9)
        .setLinearDamping(2.1);
      const rb = rapierWorld.createRigidBody(rbDesc);
      rapierWorld.createCollider(
        RAPIER.ColliderDesc.ball(0.06).setMass(0.04).setRestitution(0.35),
        rb
      );
      snowPhysicsBodies.push({
        rb,
        phase: Math.random() * Math.PI * 2,
      });
    }
  } catch {
    // Graceful non-WASM fallback animation below
  }

  const TOTAL_SNOW = 650;
  const snowPositions = new Float32Array(TOTAL_SNOW * 3);
  const ambientMeta = [];
  for (let i = 0; i < TOTAL_SNOW; i++) {
    snowPositions[i * 3] = (Math.random() - 0.5) * 28;
    snowPositions[i * 3 + 1] = -8 + Math.random() * 17;
    snowPositions[i * 3 + 2] = -2 + Math.random() * 13;
    ambientMeta.push({
      speed: 0.42 + Math.random() * 0.65,
      phase: Math.random() * Math.PI * 2,
    });
  }
  const snowGeo = new THREE.BufferGeometry();
  snowGeo.setAttribute('position', new THREE.BufferAttribute(snowPositions, 3));
  const snowMat = new THREE.PointsMaterial({
    size: 0.16,
    map: createSoftCircleTexture('rgba(255,255,255,0.96)', 'rgba(235,245,255,0.45)', 64),
    transparent: true,
    opacity: 0.88,
    depthWrite: false,
  });
  const snowPoints = new THREE.Points(snowGeo, snowMat);
  scene.add(snowPoints);

  const onResize = () => {
    if (state.destroyed) return;
    camera.aspect = window.innerWidth / Math.max(1, window.innerHeight);
    camera.updateProjectionMatrix();
    renderer.setSize(window.innerWidth, window.innerHeight);
    fitBackdropPlane();
  };
  window.addEventListener('resize', onResize, { passive: true });

  let lastTime = performance.now();
  let rafId = 0;

  const animate = (nowMs) => {
    if (state.destroyed) return;
    rafId = requestAnimationFrame(animate);

    const dt = Math.min(0.05, Math.max(0.001, (nowMs - lastTime) / 1000));
    lastTime = nowMs;
    const elapsed = nowMs * 0.001;

    state.smoothNdc.lerp(state.pointerNdc, 0.065);
    state.mistOpacity += (state.targetMistOpacity - state.mistOpacity) * 0.04;

    // Gentle mouse-follow 3D camera parallax over the exact winter forest & rails
    camera.position.x = baseCamPos.x + state.smoothNdc.x * 0.72;
    camera.position.y = baseCamPos.y + state.smoothNdc.y * 0.42;
    camera.lookAt(state.smoothNdc.x * 0.25, state.smoothNdc.y * 0.15, -12);

    // Subtle background plane counter-drift for rich depth perception
    bgGroup.rotation.y = state.smoothNdc.x * 0.018;
    bgGroup.rotation.x = -state.smoothNdc.y * 0.012;

    // Drift fog wisps gently across the valley
    for (const sp of mistSprites) {
      const { baseX, speed, phase } = sp.userData;
      sp.position.x = baseX + Math.sin(elapsed * speed + phase) * 2.6 + state.smoothNdc.x * 0.9;
      sp.material.opacity = state.mistOpacity;
    }

    // Step Rapier physics snow & pointer wake
    if (rapierWorld && pointerBody) {
      const px = state.smoothNdc.x * 9.5;
      const py = state.smoothNdc.y * 5.6;
      const pz = 5.5;
      pointerBody.setNextKinematicTranslation({ x: px, y: py, z: pz });

      for (let i = 0; i < snowPhysicsBodies.length; i++) {
        const { rb, phase } = snowPhysicsBodies[i];
        const pos = rb.translation();
        const windX = Math.sin(elapsed * 0.55 + phase) * 0.0055;
        const dx = pos.x - px;
        const dy = pos.y - py;
        const dz = pos.z - pz;
        const distSq = dx * dx + dy * dy + dz * dz;
        if (distSq < 14 && distSq > 0.04) {
          const strength = 0.028 / distSq;
          rb.applyImpulse({ x: dx * strength + windX, y: (dy + 0.35) * strength, z: dz * strength * 0.35 }, true);
        } else {
          rb.applyImpulse({ x: windX, y: 0, z: 0 }, true);
        }

        if (pos.y < -8.5) {
          rb.setTranslation(
            { x: (Math.random() - 0.5) * 24, y: 8.5 + Math.random() * 2.5, z: 1 + Math.random() * 9 },
            true
          );
          rb.setLinvel({ x: (Math.random() - 0.5) * 0.2, y: -0.2, z: 0 }, true);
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

    const startIdx = rapierWorld ? snowPhysicsBodies.length : 0;
    for (let i = startIdx; i < TOTAL_SNOW; i++) {
      const m = ambientMeta[i];
      let y = snowPositions[i * 3 + 1] - dt * m.speed;
      let x = snowPositions[i * 3] + Math.sin(elapsed * 0.65 + m.phase) * dt * 0.32;
      if (y < -8.5) {
        y = 8.5 + Math.random() * 2.5;
        x = (Math.random() - 0.5) * 28;
      }
      snowPositions[i * 3] = x;
      snowPositions[i * 3 + 1] = y;
    }
    snowGeo.attributes.position.needsUpdate = true;

    renderer.render(scene, camera);
  };

  rafId = requestAnimationFrame(animate);

  return {
    setFogState({ density = 0.024 } = {}) {
      state.targetMistOpacity = Math.max(0.12, Math.min(0.4, (density - 0.01) * 14));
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
