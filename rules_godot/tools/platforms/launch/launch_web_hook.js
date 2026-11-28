// The page side of `bazel run` for a web application: reports the engine's log and exit
// code to the launcher's server. The server inserts this script after the page's engine
// script and wraps the page's `new Engine(GODOT_CONFIG)` in window.__rulesGodot, since
// Engine is a script-scoped binding whose instances cannot be patched from outside.
(function () {
	'use strict';
	const launch = window.__RULES_GODOT__ || {};
	let sequence = 0;
	// Each page load numbers its events anew; the launcher tells loads apart by this.
	const load = Date.now() + Math.random();

	// One request in flight at a time, carrying every event queued meanwhile: a burst of
	// prints with a request each loses lines.
	// A batch that does not arrive goes back to the front of the queue and is sent again:
	// the launcher prints events only in order, so one lost batch would hold back the exit.
	const queue = [];
	let sending = false;
	function flush() {
		if (sending || queue.length === 0) {
			return;
		}
		sending = true;
		const batch = queue.splice(0, queue.length);
		fetch('/__rules_godot/events', {
			method: 'POST',
			body: JSON.stringify(batch),
		}).then(function (response) {
			if (!response.ok) {
				throw new Error('the launcher refused the events: ' + response.status);
			}
			sending = false;
			flush();
		}).catch(function () {
			// The launcher is busy or gone: try again shortly.
			queue.unshift.apply(queue, batch);
			setTimeout(function () {
				sending = false;
				flush();
			}, 250);
		});
	}
	function whenSent(callback) {
		if (!sending && queue.length === 0) {
			callback();
		} else {
			setTimeout(whenSent, 50, callback);
		}
	}
	function report(kind, data) {
		queue.push(Object.assign({ load: load, seq: sequence++, kind: kind }, data));
		flush();
	}

	// A service worker an earlier run left at this origin serves that run's cached page,
	// with its arguments, and keeps doing so. The run's first page removes it with its
	// caches, and reloads when the worker served this page; until then the stale page
	// reports nothing.
	const clear = launch.clearServiceWorkers === true && 'serviceWorker' in navigator;
	const stale = clear && navigator.serviceWorker.controller !== null;
	function send(kind, data) {
		if (!stale) {
			report(kind, data);
		}
	}
	if (clear) {
		navigator.serviceWorker.getRegistrations().then(function (registrations) {
			if (registrations.length === 0) {
				return;
			}
			return Promise.all(registrations.map(function (registration) {
				return registration.unregister();
			})).then(function () {
				return window.caches ? caches.keys() : [];
			}).then(function (names) {
				return Promise.all(names.map(function (name) {
					return caches.delete(name);
				}));
			}).then(function () {
				report('service-worker-removed', { text: location.origin });
				if (stale) {
					whenSent(function () {
						location.reload();
					});
				}
			});
		}).catch(function (error) {
			report('page-error', { text: 'cannot remove an earlier service worker: ' + error });
		});
	}

	window.addEventListener('error', function (event) {
		send('page-error', { text: String(event.message || event) });
	});
	// What the page shows in place of the canvas, such as missing browser features.
	document.addEventListener('DOMContentLoaded', function () {
		const notice = document.getElementById('status-notice');
		if (notice) {
			new MutationObserver(function () {
				send('notice', { text: notice.innerText });
			}).observe(notice, { childList: true, subtree: true, characterData: true });
		}
	});

	// A quit in the first frames closes Godot's audio context while its audio worklet still
	// loads: constructing the AudioWorkletNode on the closed context then throws, Godot's
	// worklet close waits for that node forever, and the engine never calls onExit. A node
	// that does nothing, in place of one on a closed context, lets the close finish, so the
	// exit arrives with the application's own code. Only the served page has this; the
	// application's files keep Godot's behavior.
	const AudioNode = window.AudioWorkletNode;
	if (typeof AudioNode === 'function') {
		const closed = function (context) {
			return !(context instanceof BaseAudioContext) || context.state === 'closed';
		};
		const silent = function () {
			return {
				connect: function () {},
				disconnect: function () {},
				port: { postMessage: function () {}, onmessage: null, close: function () {} },
			};
		};
		window.AudioWorkletNode = function (context, name, options) {
			return closed(context) ? silent() : new AudioNode(context, name, options);
		};
		window.AudioWorkletNode.prototype = AudioNode.prototype;
	}

	window.__rulesGodot = function (config) {
		const hooks = {
			onPrint: function () {
				send('stdout', { text: Array.prototype.join.call(arguments, ' ') });
			},
			onPrintError: function () {
				send('stderr', { text: Array.prototype.join.call(arguments, ' ') });
			},
			onExit: function (code) {
				send('exit', { code: code });
			},
		};
		if (Array.isArray(launch.args)) {
			hooks.args = (config.args || []).concat(launch.args);
		}
		return Object.assign({}, config, hooks);
	};
}());
