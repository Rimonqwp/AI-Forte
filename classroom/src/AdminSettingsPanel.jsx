import React, { useEffect, useMemo, useState } from 'react';
import {
  ArrowCounterClockwise,
  ArrowDown,
  ArrowUp,
  CheckCircle,
  CircleNotch,
  Cloud,
  Cpu,
  Desktop,
  FloppyDisk,
  GraphicsCard,
  Info,
  PencilSimple,
  PlugsConnected,
  Plus,
  Sparkle,
  Star,
  TerminalWindow,
  Trash,
  Warning,
  XCircle,
} from '@phosphor-icons/react';
import { fetchAdminSettings, saveAdminDevices, saveAdminModels, testAdminDevice, testAdminModel } from './admin-api.js';
import './admin-settings.css';

const RULES = 'rules';

const BUILTIN_DEVICE_HINTS = {
  mac: '运行工作台的这台 Mac，MuScriptor 使用 Apple MPS，Dettato 使用 CPU。',
  gpu: '局域网显卡电脑：在那台电脑运行 scripts/start_gpu_worker.bat，或在 .env 设置 WORKBENCH_GPU_URL / WORKBENCH_GPU_TOKEN。',
  cloud: '在 .env 设置 WORKBENCH_CLOUD_SSH=用户@主机:端口（多台用逗号分隔），工作台自动建立 SSH 隧道。',
  gcp: '在 .env 设置 WORKBENCH_GCP_JOB 与 WORKBENCH_GCP_BUCKET，按需启动 Cloud Run GPU，转完自动关机。',
};

const ADD_DEVICE_KINDS = [
  {
    kind: 'worker',
    title: 'GPU 转录服务',
    Icon: GraphicsCard,
    desc: '在显卡电脑上运行 scripts/start_gpu_worker.bat（Windows）或 python -m workbench.gpu_worker，窗口会显示服务地址和令牌，填到这里即可。适合局域网或有固定地址的电脑。',
  },
  {
    kind: 'ssh',
    title: 'SSH 云服务器',
    Icon: Cloud,
    desc: '租用的云 GPU 服务器。工作台通过 SSH 隧道连接并自动读取服务令牌，无需对外开放端口。需要本机已配置可登录该服务器的 SSH 私钥。',
  },
];

let draftSeq = 0;
const newKey = () => `new-${++draftSeq}`;

function modelDraft(m) {
  return { _key: m.id, id: m.id, model: m.model, label: m.label, endpoint: m.endpoint, enabled: m.enabled, api_key: '', clear_key: false };
}

function deviceDraft(d) {
  return {
    _key: d.id,
    id: d.id,
    kind: d.kind,
    label: d.label,
    enabled: d.enabled,
    url: d.url || '',
    token: '',
    clear_token: false,
    ssh: d.ssh || '',
    ssh_key: d.ssh_key || '',
    home: d.home || '',
  };
}

function draftsFrom(view) {
  return {
    models: view.models.map(modelDraft),
    rules: { ...view.rules },
    defaultArranger: view.default_arranger,
    devices: view.devices.map(deviceDraft),
    defaultDevice: view.default_device,
  };
}

function move(list, index, delta) {
  const next = [...list];
  const target = index + delta;
  if (target < 0 || target >= next.length) return list;
  [next[index], next[target]] = [next[target], next[index]];
  return next;
}

function deviceIcon(kind) {
  if (kind === 'mac') return Desktop;
  if (kind === 'cloud' || kind === 'gcp' || kind === 'ssh') return Cloud;
  return GraphicsCard;
}

function TestLine({ result }) {
  if (!result) return null;
  if (result.loading) {
    return (
      <p className="ast-test is-loading">
        <CircleNotch size={13} className="admin-spin" />
        正在测试连接…
      </p>
    );
  }
  return (
    <p className={`ast-test ${result.ok ? 'is-ok' : 'is-fail'}`}>
      {result.ok ? <CheckCircle size={13} weight="fill" /> : <XCircle size={13} weight="fill" />}
      {result.detail}
    </p>
  );
}

function RowActions({ index, count, onMove, isDefault, canDefault, onDefault, onTest, testDisabled, testTitle, editing, onEdit, onDelete, label }) {
  return (
    <div className="ast-actions">
      <button
        type="button"
        className={`ast-default ${isDefault ? 'is-on' : ''}`}
        disabled={!canDefault && !isDefault}
        aria-pressed={isDefault}
        title={isDefault ? '当前默认' : canDefault ? '设为默认' : '启用后才能设为默认'}
        onClick={onDefault}
      >
        <Star size={13} weight={isDefault ? 'fill' : 'regular'} />
        {isDefault ? '默认' : '设为默认'}
      </button>
      {onTest && (
        <button type="button" className="admin-btn compact" disabled={testDisabled} title={testTitle} onClick={onTest}>
          <PlugsConnected size={13} />
          测试
        </button>
      )}
      <button
        type="button"
        className={`aum-icon-btn ${editing ? 'is-active' : ''}`}
        aria-expanded={editing}
        title={editing ? '收起编辑' : '编辑'}
        aria-label={`编辑 ${label}`}
        onClick={onEdit}
      >
        <PencilSimple size={14} />
      </button>
      <span className="ast-order">
        <button type="button" className="ast-order-btn" disabled={index === 0} aria-label={`上移 ${label}`} onClick={() => onMove(-1)}>
          <ArrowUp size={12} weight="bold" />
        </button>
        <button type="button" className="ast-order-btn" disabled={index === count - 1} aria-label={`下移 ${label}`} onClick={() => onMove(1)}>
          <ArrowDown size={12} weight="bold" />
        </button>
      </span>
      {onDelete ? (
        <button type="button" className="aum-icon-btn is-danger" title="删除" aria-label={`删除 ${label}`} onClick={onDelete}>
          <Trash size={14} />
        </button>
      ) : (
        <span className="ast-action-spacer" aria-hidden="true" />
      )}
    </div>
  );
}

function SaveBar({ dirty, saving, onReset, onSave }) {
  return (
    <div className="admin-chip-row">
      <button type="button" className="admin-btn compact" disabled={!dirty || saving} onClick={onReset}>
        <ArrowCounterClockwise size={13} />
        还原
      </button>
      <button type="button" className="admin-btn compact primary" disabled={!dirty || saving} onClick={onSave}>
        {saving ? <CircleNotch size={13} className="admin-spin" /> : <FloppyDisk size={13} />}
        {saving ? '保存中…' : '保存更改'}
      </button>
    </div>
  );
}

function UsageLine({ stat }) {
  if (!stat?.runs) return <span className="ast-usage is-empty">暂无加花调用</span>;
  const keep = stat.avg_keep_ratio === null || stat.avg_keep_ratio === undefined ? null : Math.round(stat.avg_keep_ratio * 100);
  return (
    <span className="ast-usage">
      <span>
        调用 <b>{stat.runs.toLocaleString('zh-CN')}</b> 次
      </span>
      {stat.id !== RULES && (
        <span>
          采纳 <b>{stat.model_applied}</b> · 回退 <b className={stat.fallback_count ? 'is-warn' : ''}>{stat.fallback_count}</b>
        </span>
      )}
      {keep !== null && (
        <span>
          平均保留 <b>{keep}%</b>
        </span>
      )}
      {stat.id !== RULES && (
        <span>
          <b>{Number(stat.total_tokens || 0).toLocaleString('zh-CN')}</b> Tokens
        </span>
      )}
    </span>
  );
}

export function AdminSettingsPanel({ onChanged, notify, stats = [] }) {
  const [view, setView] = useState(null);
  const [draft, setDraft] = useState(null);
  const [loadError, setLoadError] = useState('');
  const [modelError, setModelError] = useState('');
  const [deviceError, setDeviceError] = useState('');
  const [saving, setSaving] = useState('');
  const [editing, setEditing] = useState({});
  const [tests, setTests] = useState({});
  const [addingDevice, setAddingDevice] = useState(false);

  const statsById = useMemo(() => new Map((stats || []).map(item => [item.id, item])), [stats]);

  const apply = next => {
    setView(next);
    setDraft(draftsFrom(next));
    setEditing({});
  };

  useEffect(() => {
    let cancelled = false;
    fetchAdminSettings()
      .then(res => {
        if (!cancelled) apply(res);
      })
      .catch(err => {
        if (!cancelled) setLoadError(err.message || '加载配置失败。');
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const saved = useMemo(() => (view ? draftsFrom(view) : null), [view]);
  const modelsDirty = Boolean(
    draft &&
      saved &&
      JSON.stringify([draft.models, draft.rules, draft.defaultArranger]) !== JSON.stringify([saved.models, saved.rules, saved.defaultArranger]),
  );
  const devicesDirty = Boolean(
    draft && saved && JSON.stringify([draft.devices, draft.defaultDevice]) !== JSON.stringify([saved.devices, saved.defaultDevice]),
  );

  if (loadError) {
    return (
      <section className="admin-panel">
        <div className="admin-notice is-error" role="alert">
          <Warning size={18} weight="fill" />
          <span>{loadError}</span>
        </div>
      </section>
    );
  }

  if (!draft) {
    return (
      <section className="admin-panel">
        <div className="admin-empty" role="status">
          <CircleNotch size={26} className="admin-spin" />
          <p>正在读取加花模型与显卡配置…</p>
        </div>
      </section>
    );
  }

  const savedModel = id => view.models.find(m => m.id === id);
  const savedDevice = id => view.devices.find(d => d.id === id);
  const toggleEdit = key => setEditing(prev => ({ ...prev, [key]: !prev[key] }));
  const setModels = fn => setDraft(prev => ({ ...prev, models: fn(prev.models) }));
  const setDevices = fn => setDraft(prev => ({ ...prev, devices: fn(prev.devices) }));
  const patchModel = (key, patch) => setModels(list => list.map(m => (m._key === key ? { ...m, ...patch } : m)));
  const patchDevice = (key, patch) => setDevices(list => list.map(d => (d._key === key ? { ...d, ...patch } : d)));

  const runTest = async (kind, id) => {
    const key = `${kind}:${id}`;
    setTests(prev => ({ ...prev, [key]: { loading: true } }));
    try {
      const res = kind === 'model' ? await testAdminModel(id) : await testAdminDevice(id);
      const ok = kind === 'model' ? res.ok : res.available;
      const detail =
        kind === 'model'
          ? res.detail
          : [res.device, res.memory_gb ? `${res.memory_gb} GB` : '', res.detail].filter(Boolean).join(' · ');
      setTests(prev => ({ ...prev, [key]: { ok, detail } }));
    } catch (err) {
      setTests(prev => ({ ...prev, [key]: { ok: false, detail: err.message || '测试失败。' } }));
    }
  };

  const saveModels = async () => {
    setSaving('models');
    setModelError('');
    try {
      const next = await saveAdminModels({
        models: draft.models.map(m => ({
          id: m.id || null,
          model: m.model,
          label: m.label,
          endpoint: m.endpoint,
          enabled: m.enabled,
          api_key: m.api_key || null,
          clear_key: Boolean(m.clear_key),
        })),
        rules: draft.rules,
        default_arranger: draft.defaultArranger,
      });
      setView(next);
      setDraft(prev => ({ ...draftsFrom(next), devices: prev.devices, defaultDevice: prev.defaultDevice }));
      setEditing({});
      notify?.('加花模型配置已保存，AI 识谱工作台会立即使用新的列表。');
      onChanged?.();
    } catch (err) {
      setModelError(err.message || '保存失败。');
    } finally {
      setSaving('');
    }
  };

  const saveDevices = async () => {
    setSaving('devices');
    setDeviceError('');
    try {
      const next = await saveAdminDevices({
        devices: draft.devices.map(d => ({
          id: d.id || null,
          kind: d.kind,
          label: d.label,
          enabled: d.enabled,
          ...(d.kind === 'worker' ? { url: d.url, token: d.token || null, clear_token: Boolean(d.clear_token) } : {}),
          ...(d.kind === 'ssh' ? { ssh: d.ssh, ssh_key: d.ssh_key || null, home: d.home || null } : {}),
        })),
        default_device: draft.defaultDevice,
      });
      setView(next);
      setDraft(prev => ({ ...draftsFrom(next), models: prev.models, rules: prev.rules, defaultArranger: prev.defaultArranger }));
      setEditing({});
      setAddingDevice(false);
      notify?.('显卡配置已保存，AI 识谱工作台会立即使用新的列表。');
      onChanged?.();
    } catch (err) {
      setDeviceError(err.message || '保存失败。');
    } finally {
      setSaving('');
    }
  };

  const addModel = () => {
    const key = newKey();
    setModels(list => [...list, { _key: key, id: null, model: '', label: '', endpoint: 'https://', enabled: true, api_key: '', clear_key: false }]);
    setEditing(prev => ({ ...prev, [key]: true }));
  };

  const addDevice = kind => {
    const key = newKey();
    setDevices(list => [
      ...list,
      { _key: key, id: null, kind, label: '', enabled: true, url: kind === 'worker' ? 'http://' : '', token: '', clear_token: false, ssh: '', ssh_key: '', home: '' },
    ]);
    setEditing(prev => ({ ...prev, [key]: true }));
    setAddingDevice(false);
  };

  const enabledArrangers = new Set([
    ...draft.models.filter(m => m.enabled && m.id).map(m => m.id),
    ...(draft.rules.enabled ? [RULES] : []),
  ]);

  const removedStats = (stats || []).filter(
    item => item.runs && item.id !== RULES && !view.models.some(m => m.id === item.id),
  );

  return (
    <div className="ast">
      {/* ---------- Embellishment models ---------- */}
      <section className="admin-panel">
        <div className="admin-panel-head">
          <div className="admin-panel-title">
            <h2>
              <Sparkle size={18} weight="duotone" />
              加花模型配置
            </h2>
            <p>启用的模型会按这里的顺序出现在 AI 识谱工作台；默认模型会被自动选中。</p>
          </div>
          <div className="admin-chip-row">
            <button type="button" className="admin-btn compact" onClick={addModel}>
              <Plus size={13} weight="bold" />
              添加模型
            </button>
            <SaveBar
              dirty={modelsDirty}
              saving={saving === 'models'}
              onReset={() => {
                setDraft(prev => ({ ...prev, models: saved.models, rules: saved.rules, defaultArranger: saved.defaultArranger }));
                setModelError('');
              }}
              onSave={saveModels}
            />
          </div>
        </div>

        {view.models.some(m => m.enabled && m.key_source === 'none') && (
          <p className="ast-hint is-warn">
            <Info size={14} />
            有启用的模型没有可用的 API Key，调用时会自动改用规则加花。请为它填写密钥，或在 .env 设置共享密钥 WORKBENCH_RELAY_KEY。
          </p>
        )}
        {modelError && (
          <div className="admin-notice is-error" role="alert">
            <Warning size={16} weight="fill" />
            <span>{modelError}</span>
          </div>
        )}

        <ul className="ast-list">
          {draft.models.map((m, index) => {
            const stored = m.id ? savedModel(m.id) : null;
            const open = Boolean(editing[m._key]);
            const rowDirty = !stored || JSON.stringify(modelDraft(stored)) !== JSON.stringify(m);
            const keyBadge = m.api_key
              ? { tone: 'orange', text: '新密钥待保存' }
              : m.clear_key
                ? { tone: 'orange', text: '密钥将清除' }
                : stored?.key_source === 'own'
                  ? { tone: 'sage', text: '独立密钥' }
                  : stored?.key_source === 'shared'
                    ? { tone: 'teal', text: '共享密钥' }
                    : { tone: 'danger', text: '未配置密钥' };
            let host = '';
            try {
              host = new URL(m.endpoint).host;
            } catch {
              host = m.endpoint;
            }
            const title = m.label || m.model || '新模型';
            return (
              <li key={m._key} className={`ast-row ${m.enabled ? '' : 'is-off'} ${open ? 'is-open' : ''}`}>
                <div className="ast-row-main">
                  <input
                    type="checkbox"
                    className="aum-switch"
                    checked={m.enabled}
                    aria-label={`${m.enabled ? '停用' : '启用'} ${title}`}
                    onChange={e => patchModel(m._key, { enabled: e.target.checked })}
                  />
                  <span className="ast-icon">
                    <Sparkle size={16} weight="duotone" />
                  </span>
                  <div className="ast-info">
                    <div className="ast-title">
                      <strong>{title}</strong>
                      {!m.enabled && <span className="admin-badge sand">已停用</span>}
                      {!stored && <span className="admin-badge purple">新增</span>}
                      <span className={`admin-badge ${keyBadge.tone}`}>{keyBadge.text}</span>
                    </div>
                    <small className="ast-meta">
                      <span className="admin-mono">{m.model || '未填写模型 ID'}</span>
                      {host && <span>{host}</span>}
                    </small>
                    {stored && <UsageLine stat={statsById.get(m.id)} />}
                  </div>
                  <RowActions
                    index={index}
                    count={draft.models.length}
                    label={title}
                    onMove={delta => setModels(list => move(list, index, delta))}
                    isDefault={Boolean(m.id) && draft.defaultArranger === m.id}
                    canDefault={Boolean(m.id) && m.enabled}
                    onDefault={() => m.id && m.enabled && setDraft(prev => ({ ...prev, defaultArranger: m.id }))}
                    onTest={() => runTest('model', m.id)}
                    testDisabled={!stored || rowDirty || tests[`model:${m.id}`]?.loading}
                    testTitle={!stored || rowDirty ? '请先保存更改再测试' : '向接口发送一次极短的请求'}
                    editing={open}
                    onEdit={() => toggleEdit(m._key)}
                    onDelete={() => setModels(list => list.filter(x => x._key !== m._key))}
                  />
                </div>
                <TestLine result={m.id ? tests[`model:${m.id}`] : null} />
                {open && (
                  <div className="ast-form">
                    <label className="aum-field">
                      <span>显示名称</span>
                      <input type="text" value={m.label} maxLength={60} placeholder="例如 Claude Opus 5.5" onChange={e => patchModel(m._key, { label: e.target.value })} />
                    </label>
                    <label className="aum-field">
                      <span>模型 ID</span>
                      <input
                        type="text"
                        className="ast-mono-input"
                        value={m.model}
                        maxLength={120}
                        placeholder="接口要求的 model 参数，例如 claude-opus-5-5"
                        onChange={e => patchModel(m._key, { model: e.target.value })}
                      />
                    </label>
                    <label className="aum-field is-wide">
                      <span>接口地址（OpenAI 兼容）</span>
                      <input
                        type="url"
                        className="ast-mono-input"
                        value={m.endpoint}
                        maxLength={300}
                        placeholder="https://api.example.com/v1"
                        onChange={e => patchModel(m._key, { endpoint: e.target.value })}
                      />
                      <small>填写到 /v1 即可，系统会自动补全 /chat/completions。</small>
                    </label>
                    <label className="aum-field is-wide">
                      <span>API Key</span>
                      <input
                        type="password"
                        className="ast-mono-input"
                        autoComplete="new-password"
                        value={m.api_key}
                        maxLength={400}
                        placeholder={stored?.key_source === 'own' ? '已保存，留空则保持不变' : '留空则使用共享密钥 WORKBENCH_RELAY_KEY'}
                        onChange={e => patchModel(m._key, { api_key: e.target.value, clear_key: false })}
                      />
                      <small>
                        密钥保存在工作台本机的 .env（{stored?.key_env || '保存后自动生成变量名'}），不会再显示或发送到浏览器。
                      </small>
                    </label>
                    {stored?.key_source === 'own' && !m.api_key && (
                      <label className="ast-check">
                        <input type="checkbox" checked={m.clear_key} onChange={e => patchModel(m._key, { clear_key: e.target.checked })} />
                        清除这个模型已保存的密钥
                      </label>
                    )}
                  </div>
                )}
              </li>
            );
          })}

          <li className={`ast-row ${draft.rules.enabled ? '' : 'is-off'} ${editing[RULES] ? 'is-open' : ''}`}>
            <div className="ast-row-main">
              <input
                type="checkbox"
                className="aum-switch"
                checked={draft.rules.enabled}
                aria-label={`${draft.rules.enabled ? '停用' : '启用'}规则加花`}
                onChange={e => setDraft(prev => ({ ...prev, rules: { ...prev.rules, enabled: e.target.checked } }))}
              />
              <span className="ast-icon is-local">
                <Cpu size={16} weight="duotone" />
              </span>
              <div className="ast-info">
                <div className="ast-title">
                  <strong>{draft.rules.label}</strong>
                  {!draft.rules.enabled && <span className="admin-badge sand">已停用</span>}
                  <span className="admin-badge sage">本地规则</span>
                </div>
                <small className="ast-meta">
                  <span className="admin-mono">rules</span>
                  <span>不调用模型；任何模型调用失败时也会自动改用规则加花</span>
                </small>
                <UsageLine stat={statsById.get(RULES)} />
              </div>
              <div className="ast-actions">
                <button
                  type="button"
                  className={`ast-default ${draft.defaultArranger === RULES ? 'is-on' : ''}`}
                  disabled={!draft.rules.enabled && draft.defaultArranger !== RULES}
                  aria-pressed={draft.defaultArranger === RULES}
                  onClick={() => draft.rules.enabled && setDraft(prev => ({ ...prev, defaultArranger: RULES }))}
                >
                  <Star size={13} weight={draft.defaultArranger === RULES ? 'fill' : 'regular'} />
                  {draft.defaultArranger === RULES ? '默认' : '设为默认'}
                </button>
                <button
                  type="button"
                  className={`aum-icon-btn ${editing[RULES] ? 'is-active' : ''}`}
                  aria-expanded={Boolean(editing[RULES])}
                  aria-label="编辑规则加花名称"
                  onClick={() => toggleEdit(RULES)}
                >
                  <PencilSimple size={14} />
                </button>
                <span className="ast-order-placeholder" aria-hidden="true" />
                <span className="ast-action-spacer" aria-hidden="true" />
              </div>
            </div>
            {editing[RULES] && (
              <div className="ast-form">
                <label className="aum-field is-wide">
                  <span>显示名称</span>
                  <input
                    type="text"
                    value={draft.rules.label}
                    maxLength={60}
                    onChange={e => setDraft(prev => ({ ...prev, rules: { ...prev.rules, label: e.target.value } }))}
                  />
                </label>
              </div>
            )}
          </li>
        </ul>
        {!enabledArrangers.has(draft.defaultArranger) && (
          <p className="ast-hint is-warn">
            <Warning size={14} />
            当前默认加花模型已停用或尚未保存，请重新选择一个启用的默认模型。
          </p>
        )}
        {removedStats.length > 0 && (
          <p className="ast-hint">
            <Info size={14} />
            已移除模型的历史调用：
            {removedStats.map(item => `${item.label || item.id} ${item.runs} 次`).join('，')}
          </p>
        )}
      </section>

      {/* ---------- Transcription devices ---------- */}
      <section className="admin-panel">
        <div className="admin-panel-head">
          <div className="admin-panel-title">
            <h2>
              <GraphicsCard size={18} weight="duotone" />
              转录显卡配置
            </h2>
            <p>启用的设备会按这里的顺序出现在 AI 识谱工作台的「转录设备」中；默认设备会被自动选中。</p>
          </div>
          <div className="admin-chip-row">
            <button type="button" className={`admin-btn compact ${addingDevice ? 'is-active' : ''}`} aria-expanded={addingDevice} onClick={() => setAddingDevice(v => !v)}>
              <Plus size={13} weight="bold" />
              添加显卡
            </button>
            <SaveBar
              dirty={devicesDirty}
              saving={saving === 'devices'}
              onReset={() => {
                setDraft(prev => ({ ...prev, devices: saved.devices, defaultDevice: saved.defaultDevice }));
                setDeviceError('');
              }}
              onSave={saveDevices}
            />
          </div>
        </div>

        {addingDevice && (
          <div className="ast-add-kinds">
            {ADD_DEVICE_KINDS.map(({ kind, title, Icon, desc }) => (
              <button key={kind} type="button" className="ast-add-kind" onClick={() => addDevice(kind)}>
                <span className="ast-add-icon">
                  <Icon size={20} weight="duotone" />
                </span>
                <span>
                  <strong>{title}</strong>
                  <small>{desc}</small>
                </span>
              </button>
            ))}
          </div>
        )}

        {deviceError && (
          <div className="admin-notice is-error" role="alert">
            <Warning size={16} weight="fill" />
            <span>{deviceError}</span>
          </div>
        )}

        <ul className="ast-list">
          {draft.devices.map((d, index) => {
            const stored = d.id ? savedDevice(d.id) : null;
            const open = Boolean(editing[d._key]);
            const rowDirty = !stored || JSON.stringify(deviceDraft(stored)) !== JSON.stringify(d);
            const builtin = ['mac', 'gpu', 'cloud', 'gcp'].includes(d.kind);
            const status = stored?.status;
            const Icon = deviceIcon(d.kind);
            const title = d.label || '新显卡';
            const target = d.kind === 'worker' ? d.url : d.kind === 'ssh' ? d.ssh : '';
            return (
              <li key={d._key} className={`ast-row ${d.enabled ? '' : 'is-off'} ${open ? 'is-open' : ''}`}>
                <div className="ast-row-main">
                  <input
                    type="checkbox"
                    className="aum-switch"
                    checked={d.enabled}
                    aria-label={`${d.enabled ? '停用' : '启用'} ${title}`}
                    onChange={e => patchDevice(d._key, { enabled: e.target.checked })}
                  />
                  <span className={`ast-icon ${status?.available ? 'is-online' : ''}`}>
                    <Icon size={16} weight="duotone" />
                  </span>
                  <div className="ast-info">
                    <div className="ast-title">
                      <strong>{title}</strong>
                      {!d.enabled && <span className="admin-badge sand">已停用</span>}
                      {!stored && <span className="admin-badge purple">新增</span>}
                      <span className="admin-badge teal">{view.device_kinds?.[d.kind] || d.kind}</span>
                      {d.enabled && status && (
                        <span className={`admin-badge ${status.available ? 'sage' : 'sand'}`}>{status.available ? '在线' : '离线'}</span>
                      )}
                    </div>
                    <small className="ast-meta">
                      {status?.device && <span className="ast-gpu">{status.device}</span>}
                      {target && <span className="admin-mono">{target}</span>}
                      {d.enabled && status?.detail ? <span title={status.detail}>{status.detail}</span> : !d.enabled ? <span>停用后不会出现在工作台</span> : null}
                    </small>
                  </div>
                  <RowActions
                    index={index}
                    count={draft.devices.length}
                    label={title}
                    onMove={delta => setDevices(list => move(list, index, delta))}
                    isDefault={Boolean(d.id) && draft.defaultDevice === d.id}
                    canDefault={Boolean(d.id) && d.enabled}
                    onDefault={() => d.id && d.enabled && setDraft(prev => ({ ...prev, defaultDevice: d.id }))}
                    onTest={() => runTest('device', d.id)}
                    testDisabled={!stored || rowDirty || tests[`device:${d.id}`]?.loading}
                    testTitle={!stored || rowDirty ? '请先保存更改再测试' : '连接设备并读取显卡信息'}
                    editing={open}
                    onEdit={() => toggleEdit(d._key)}
                    onDelete={builtin ? null : () => setDevices(list => list.filter(x => x._key !== d._key))}
                  />
                </div>
                <TestLine result={d.id ? tests[`device:${d.id}`] : null} />
                {open && (
                  <div className="ast-form">
                    <label className={`aum-field ${builtin ? 'is-wide' : ''}`}>
                      <span>显示名称</span>
                      <input
                        type="text"
                        value={d.label}
                        maxLength={80}
                        placeholder="例如 RTX 5090 工作站"
                        onChange={e => patchDevice(d._key, { label: e.target.value })}
                      />
                    </label>
                    {builtin && (
                      <p className="ast-form-note is-wide">
                        <Info size={14} />
                        {BUILTIN_DEVICE_HINTS[d.kind]}
                      </p>
                    )}
                    {d.kind === 'worker' && (
                      <>
                        <label className="aum-field">
                          <span>转录服务地址</span>
                          <input
                            type="url"
                            className="ast-mono-input"
                            value={d.url}
                            maxLength={300}
                            placeholder="http://192.168.1.20:8011"
                            onChange={e => patchDevice(d._key, { url: e.target.value })}
                          />
                        </label>
                        <label className="aum-field is-wide">
                          <span>服务令牌</span>
                          <input
                            type="password"
                            className="ast-mono-input"
                            autoComplete="new-password"
                            value={d.token}
                            maxLength={300}
                            placeholder={stored?.token_set ? '已保存，留空则保持不变' : '复制显卡电脑窗口里显示的 WORKBENCH_GPU_TOKEN'}
                            onChange={e => patchDevice(d._key, { token: e.target.value })}
                          />
                          <small>令牌保存在工作台本机的 .env，不会再显示或发送到浏览器。显卡电脑需放行 8011 端口。</small>
                        </label>
                      </>
                    )}
                    {d.kind === 'ssh' && (
                      <>
                        <label className="aum-field">
                          <span>SSH 地址</span>
                          <input
                            type="text"
                            className="ast-mono-input"
                            value={d.ssh}
                            maxLength={200}
                            placeholder="root@1.2.3.4:22"
                            onChange={e => patchDevice(d._key, { ssh: e.target.value })}
                          />
                        </label>
                        <label className="aum-field">
                          <span>SSH 私钥路径（可选）</span>
                          <input
                            type="text"
                            className="ast-mono-input"
                            value={d.ssh_key}
                            maxLength={300}
                            placeholder="~/.ssh/puyadao_cloud"
                            onChange={e => patchDevice(d._key, { ssh_key: e.target.value })}
                          />
                        </label>
                        <label className="aum-field is-wide">
                          <span>服务器上的服务目录（可选）</span>
                          <input
                            type="text"
                            className="ast-mono-input"
                            value={d.home}
                            maxLength={200}
                            placeholder="/root/puyadao"
                            onChange={e => patchDevice(d._key, { home: e.target.value })}
                          />
                          <small>在服务器上用 start.sh 启动转录服务；工作台会建立 SSH 隧道并从该目录读取 worker-token.txt。</small>
                        </label>
                      </>
                    )}
                  </div>
                )}
              </li>
            );
          })}
        </ul>
        <p className="ast-hint">
          <TerminalWindow size={14} />
          内置设备（本机、局域网、云服务器、Google Cloud）的连接参数仍由工作台 .env 管理，这里可以改名、停用、排序和设为默认。
        </p>
      </section>
    </div>
  );
}
