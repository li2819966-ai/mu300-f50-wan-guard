'use strict';
'require view';

/* 蜂窝会话质量守护：把 /wan-guard.html 嵌入 LuCI 外壳，保留左侧菜单 */
return view.extend({
	load: function() { return Promise.resolve(); },

	render: function() {
		return E('div', { 'class': 'wan-guard-embed' }, [
			E('iframe', {
				src: '/wan-guard.html?v=1.0.0',
				title: '蜂窝会话质量守护',
				style: 'width:100%;height:calc(100vh - 150px);min-height:620px;border:0;border-radius:14px;background:transparent'
			})
		]);
	},

	handleSaveApply: null,
	handleSave: null,
	handleReset: null
});
