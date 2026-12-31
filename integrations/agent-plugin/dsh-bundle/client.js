window.__ModuleLoader__.load({
  id: '@local/solidworks-mcp-2019',
  factory(require) {
    const React = require('react');
    const h = React.createElement;
    const { useEffect, useMemo, useState } = React;

    const COPY = {
      zh: {
        title: 'SolidWorks 2019/2024 MCP 能力与更新',
        subtitle: '110 个 CAD 工具 · 托管 MCP 服务 · AtomGit 一键升级',
        check: '检查更新',
        checking: '检查中…',
        upgrade: '一键升级（含 MCP 服务）',
        upgrading: '升级中，请稍候…',
      upToDate: '已是最新版本',
      updateFound: '发现更新',
      pluginUpdate: '插件有更新',
      mcpUpdate: 'MCP 服务有更新',
      toolsBadge: (count) => `${count} 个工具`,
      current: '当前',
        latest: '最新',
        commands: '对话中的 / 命令',
        catalog: 'MCP 能力清单',
        search: '搜索工具名或能力说明…',
        all: '全部',
        status: '连接状态',
        repository: '上游仓库',
        none: '没有匹配的工具',
        yesUpgrade: '升级完成，MCP 连接已重建。',
        copyHint: '输入 /solidworks 提醒会话调用 SolidWorks MCP；/solidworks check 检查更新；/solidworks upgrade 一键升级。',
      },
      en: {
        title: 'SolidWorks 2019/2024 MCP capabilities and updates',
        subtitle: '110 CAD tools · managed MCP server · one-click AtomGit upgrade',
        check: 'Check for updates',
        checking: 'Checking…',
        upgrade: 'Upgrade now (including MCP)',
        upgrading: 'Upgrading, please wait…',
      upToDate: 'Up to date',
      updateFound: 'Update available',
      pluginUpdate: 'Plugin update',
      mcpUpdate: 'MCP update',
      toolsBadge: (count) => `${count} tools`,
      current: 'Current',
        latest: 'Latest',
        commands: 'Slash commands',
        catalog: 'MCP capability catalog',
        search: 'Search tool names or descriptions…',
        all: 'All',
        status: 'Server status',
        repository: 'Upstream',
        none: 'No matching tools',
        yesUpgrade: 'Upgrade complete; MCP connection restarted.',
        copyHint: 'Type /solidworks to remind the session to use SolidWorks MCP; /solidworks check to check updates; /solidworks upgrade to upgrade.',
      },
    };

    const COMMANDS = [
      ['/solidworks', 'zh: 提醒会话加载并调用 SolidWorks MCP；可附加具体需求', 'en: Remind the session to load and use SolidWorks MCP; optional request text'],
      ['/solidworks status', 'zh: 查看插件/MCP 版本与服务状态', 'en: Show plugin/MCP versions and server status'],
      ['/solidworks check', 'zh: 检查 AtomGit 仓库的插件与 MCP 更新', 'en: Check AtomGit for plugin and MCP updates'],
      ['/solidworks upgrade', 'zh: 一键升级插件与 MCP 服务并重启连接', 'en: Upgrade plugin and MCP service, then restart the connection'],
    ];

    const palette = {
      card: { background: 'var(--dsw-alias-bg-layer-1)', border: '1px solid var(--dsw-alias-border-l1)', borderRadius: 10, padding: '14px 16px' },
      nested: { background: 'var(--dsw-alias-bg-layer-2)', border: '1px solid var(--dsw-alias-border-l1)', borderRadius: 8, padding: '10px 12px' },
      muted: { color: 'var(--dsw-alias-label-secondary)' },
      text: { color: 'var(--dsw-alias-label-primary)' },
      code: {
        fontFamily: 'ui-monospace, SFMono-Regular, Menlo, Consolas, monospace',
        fontSize: 12,
        background: 'var(--dsw-alias-bg-layer-2)',
        border: '1px solid var(--dsw-alias-border-l1)',
        borderRadius: 6,
        padding: '2px 6px',
        color: 'var(--dsw-alias-label-primary)',
      },
      button: {
        cursor: 'pointer',
        opacity: 1,
        borderRadius: 8,
        border: '1px solid var(--dsw-alias-border-l2)',
        background: 'var(--dsw-alias-bg-layer-2)',
        color: 'var(--dsw-alias-label-primary)',
        padding: '7px 12px',
        fontSize: 13,
      },
      primary: {
        cursor: 'pointer',
        opacity: 1,
        borderRadius: 8,
        border: '1px solid var(--dsw-alias-brand-primary)',
        background: 'var(--dsw-alias-brand-primary)',
        color: 'var(--dsw-alias-bg-base)',
        padding: '7px 12px',
        fontSize: 13,
        fontWeight: 600,
      },
      input: {
        width: '100%',
        boxSizing: 'border-box',
        borderRadius: 8,
        border: '1px solid var(--dsw-alias-border-l1)',
        background: 'var(--dsw-alias-bg-layer-2)',
        color: 'var(--dsw-alias-label-primary)',
        padding: '8px 10px',
        fontSize: 13,
      },
    };

    function Panel({ ctx, view }) {
      const locale = ctx.get('locale');
      const [, setLocaleTick] = useState(0);
      const [catalog, setCatalog] = useState(null);
      const [status, setStatus] = useState(null);
      const [check, setCheck] = useState(null);
      const [busy, setBusy] = useState('');
      const [message, setMessage] = useState(null);
      const [log, setLog] = useState('');
      const [query, setQuery] = useState('');
      const [category, setCategory] = useState('all');
      const zh = String(locale?.getLocale?.()?.active || locale?.getSnapshot?.()?.active || 'zh').toLowerCase().startsWith('zh');
      const t = zh ? COPY.zh : COPY.en;

      useEffect(() => locale?.subscribe(() => setLocaleTick((n) => n + 1)), [locale]);

      const rpc = (action) => ctx.connection.rpc.call('/api', 'solidworks-mcp/call', { action })
        .then((result) => {
          if (!result || !result.ok) throw new Error(result?.error?.message || `RPC failed: ${action}`);
          return result.value;
        });

      useEffect(() => {
        if (view !== 'page') return;
        let active = true;
        Promise.allSettled([rpc('capabilities'), rpc('status')]).then(([caps, stat]) => {
          if (!active) return;
          if (caps.status === 'fulfilled') setCatalog(caps.value);
          else setMessage({ kind: 'error', text: String(caps.reason?.message || caps.reason) });
          if (stat.status === 'fulfilled') setStatus(stat.value);
          else setMessage({ kind: 'error', text: String(stat.reason?.message || stat.reason) });
        });
        return () => { active = false; };
      }, [view]);

      const onCheck = async () => {
        setBusy('check'); setMessage(null);
        try {
          const result = await rpc('check-update');
          setCheck(result);
          setStatus(await rpc('status'));
        } catch (error) {
          setMessage({ kind: 'error', text: String(error.message || error) });
        } finally { setBusy(''); }
      };

      const onUpgrade = async () => {
        setBusy('upgrade'); setMessage(null); setLog(t.upgrading);
        try {
          const result = await rpc('upgrade');
          setLog([...(result.summary || []), ...String(result.output || '').split(/\r?\n/).slice(-10)].filter(Boolean).join('\n'));
          setMessage(result.restartError
            ? { kind: 'error', text: `${t.yesUpgrade}\n${result.restartError}` }
            : { kind: 'success', text: t.yesUpgrade });
          setStatus(await rpc('status'));
          setCheck(await rpc('check-update'));
          setCatalog(await rpc('capabilities'));
        } catch (error) {
          setLog('');
          setMessage({ kind: 'error', text: String(error.message || error) });
        } finally { setBusy(''); }
      };

      const categories = catalog?.categories || [];
      const allTools = useMemo(() => categories.flatMap((c) => c.tools.map((tool) => ({ ...tool, category: c }))), [categories]);
      const shown = useMemo(() => {
        const needle = query.trim().toLowerCase();
        return allTools.filter((tool) => {
          if (category !== 'all' && tool.category.id !== category) return false;
          if (!needle) return true;
          return [tool.name, tool.description_zh, tool.description_en, tool.category.title_zh, tool.category.title_en]
            .some((value) => String(value || '').toLowerCase().includes(needle));
        });
      }, [allTools, category, query]);

      if (view !== 'page') return null;

      const badgeStyle = (color) => ({
        display: 'inline-block',
        fontSize: 11,
        padding: '2px 8px',
        borderRadius: 999,
        border: `1px solid ${color}`,
        color,
        fontWeight: 600,
      });
      const disabledStyle = (base, disabled) => disabled
        ? { ...base, cursor: 'not-allowed', opacity: 0.55 }
        : base;
      const progressStyle = {
        height: 4,
        marginTop: 10,
        borderRadius: 999,
        background: 'var(--dsw-alias-bg-layer-2)',
        overflow: 'hidden',
      };
      const progressBarStyle = {
        height: '100%',
        width: '35%',
        borderRadius: 999,
        background: 'var(--dsw-alias-brand-primary)',
        animation: 'solidworks-mcp-progress 1.2s ease-in-out infinite',
      };

      return h('div', { style: { display: 'flex', flexDirection: 'column', gap: 14, fontSize: 13 } },
        h('style', {}, '@keyframes solidworks-mcp-progress { 0% { transform: translateX(-100%); } 100% { transform: translateX(300%); } }'),
        h('div', { style: palette.card },
          h('div', { style: { display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' } },
            h('strong', { style: { ...palette.text, fontSize: 15 } }, t.title),
            catalog?.toolCount && h('span', { style: badgeStyle('var(--dsw-alias-brand-primary)') }, t.toolsBadge(catalog.toolCount)),
            h('span', { style: badgeStyle(status?.serverStatus?.state === 'connected'
              ? 'var(--dsw-alias-state-success-primary)'
              : 'var(--dsw-alias-state-warn-primary)') }, `${t.status}: ${status?.serverStatus?.state || 'unknown'}`),
          ),
          h('div', { style: { ...palette.muted, marginTop: 6 } }, t.subtitle),
          h('div', { style: { ...palette.muted, marginTop: 6, fontSize: 12 } },
            `${t.current}: plugin ${status?.pluginVersion || '—'} / MCP ${status?.mcpVersion || '—'} · ${t.repository}: `,
            h('a', { href: status?.repoUrl || 'https://atomgit.com/summerwindow741/SolidWorks-MCP', target: '_blank', rel: 'noreferrer' },
              status?.repoUrl || 'https://atomgit.com/summerwindow741/SolidWorks-MCP'),
          ),
          h('div', { style: { display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap', marginTop: 12 } },
            h('button', { type: 'button', style: disabledStyle(palette.button, Boolean(busy)), disabled: Boolean(busy), onClick: onCheck },
              busy === 'check' ? t.checking : t.check),
            h('button', { type: 'button', style: disabledStyle(palette.primary, Boolean(busy)), disabled: Boolean(busy), onClick: onUpgrade },
              busy === 'upgrade' ? t.upgrading : t.upgrade),
            check?.updateAvailable && h('span', { style: badgeStyle('var(--dsw-alias-state-warn-primary)') }, t.updateFound),
            check?.pluginUpdate && h('span', { style: badgeStyle('var(--dsw-alias-state-warn-primary)') }, t.pluginUpdate),
            check?.mcpUpdate && h('span', { style: badgeStyle('var(--dsw-alias-state-warn-primary)') }, t.mcpUpdate),
            check && !check.updateAvailable && h('span', { style: badgeStyle('var(--dsw-alias-state-success-primary)') }, t.upToDate),
          ),
          busy === 'upgrade' && h('div', { style: progressStyle }, h('div', { style: progressBarStyle })),
          check && h('div', { style: { ...palette.nested, marginTop: 10, fontSize: 12 } },
            h('div', {}, `${t.latest}: plugin ${check.latest?.pluginVersion || '—'} / MCP ${check.latest?.mcpVersion || '—'} (${String(check.latest?.commit || '').slice(0, 12) || '—'})`),
            check.latest?.message && h('div', { style: { ...palette.muted, marginTop: 4, whiteSpace: 'pre-wrap' } },
              String(check.latest.message).trim().split('\n')[0]),
          ),
          message && h('div', {
            role: 'alert',
            style: {
              marginTop: 10,
              whiteSpace: 'pre-wrap',
              color: message.kind === 'error'
                ? 'var(--dsw-alias-state-error-primary)'
                : 'var(--dsw-alias-state-success-primary)',
            },
          }, message.text),
          log && h('pre', { style: { ...palette.nested, marginTop: 8, maxHeight: 160, overflow: 'auto', fontSize: 11, whiteSpace: 'pre-wrap' } }, log),
        ),

        h('div', { style: palette.card },
          h('strong', { style: palette.text }, t.commands),
          h('div', { style: { ...palette.muted, marginTop: 4, fontSize: 12 } }, t.copyHint),
          h('div', { style: { display: 'flex', flexDirection: 'column', gap: 6, marginTop: 10 } },
            COMMANDS.map(([cmd, zhText, enText]) => h('div', { key: cmd, style: { display: 'flex', gap: 8, alignItems: 'baseline', flexWrap: 'wrap' } },
              h('code', { style: palette.code }, cmd),
              h('span', { style: palette.muted }, zh ? zhText : enText),
            )),
          ),
        ),

        h('div', { style: palette.card },
          h('div', { style: { display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8 } },
            h('strong', { style: palette.text }, `${t.catalog} (${allTools.length})`),
            h('input', { style: { ...palette.input, maxWidth: 280 }, value: query, placeholder: t.search, onChange: (e) => setQuery(e.target.value) }),
          ),
          h('div', { style: { display: 'flex', gap: 6, flexWrap: 'wrap', marginTop: 10 } },
            h('button', {
              type: 'button',
              style: category === 'all' ? palette.primary : palette.button,
              onClick: () => setCategory('all'),
            }, `${t.all} (${allTools.length})`),
            categories.map((c) => h('button', {
              key: c.id,
              type: 'button',
              style: category === c.id ? palette.primary : palette.button,
              onClick: () => setCategory(c.id),
            }, `${zh ? c.title_zh : c.title_en} (${c.tools.length})`)),
          ),
          h('div', { style: { marginTop: 12, display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(280px, 1fr))', gap: 8 } },
            shown.map((tool) => h('div', { key: tool.name, style: palette.nested },
              h('code', { style: { ...palette.code, fontWeight: 600 } }, tool.name),
              h('div', { style: { marginTop: 6, ...palette.text } }, zh ? tool.description_zh : tool.description_en),
              zh && h('div', { style: { marginTop: 3, fontSize: 11, ...palette.muted } }, tool.description_en),
            )),
            shown.length === 0 && h('div', { style: palette.muted }, t.none),
          ),
        ),
      );
    }

    return {
      inject: ['connection', 'slots', 'locale'],
      apply(ctx) {
        ctx.slots.inject('plugins.bundle.config', () => ctx.slots.register({
          name: 'plugins.bundle.config',
          key: '@local/solidworks-mcp-2019',
        }, (props) => h(Panel, { ctx, ...props })));
      },
    };
  },
});
