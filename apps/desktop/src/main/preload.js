'use strict';
const {contextBridge, ipcRenderer} = require('electron');

const EVENTS = ['chat:event', 'approval:request', 'approval:closed', 'browser:state', 'connectors:state', 'terminal:data', 'downloads', 'activity', 'app:event'];

contextBridge.exposeInMainWorld('aadhi', {
  invoke: (channel, ...args) => ipcRenderer.invoke('aadhi', channel, ...args),
  on: (event, callback) => {
    if (!EVENTS.includes(event)) throw new Error('Unknown event');
    const listener = (_e, payload) => callback(payload);
    ipcRenderer.on(event, listener);
    return () => ipcRenderer.removeListener(event, listener);
  },
  platform: process.platform,
});
