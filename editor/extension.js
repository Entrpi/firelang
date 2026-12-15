'use strict';

const vscode = require('vscode');
const { LanguageClient, TransportKind } = require('vscode-languageclient/node');

let client;

function settings() {
  const config = vscode.workspace.getConfiguration('fire');
  return {
    trusted: vscode.workspace.isTrusted,
    compilerPath: config.inspect('compilerPath')?.globalValue || '',
    checkOnChange: config.get('checkOnChange', true),
  };
}

async function activate(context) {
  const watcher = vscode.workspace.createFileSystemWatcher('**/{fire.lock,fire.toml,src/main.fire}');
  context.subscriptions.push(watcher);
  client = new LanguageClient('fire', 'Fire', {
    module: context.asAbsolutePath('fire-lsp.js'),
    transport: TransportKind.stdio,
  }, {
    documentSelector: [{ language: 'fire', scheme: 'file' }, { language: 'fire', scheme: 'untitled' }],
    initializationOptions: settings,
    synchronize: { fileEvents: watcher },
  });
  await client.start();
  const refresh = () => client.sendNotification('fire/settings', settings());
  context.subscriptions.push(
    vscode.workspace.onDidGrantWorkspaceTrust(refresh),
    vscode.workspace.onDidChangeConfiguration(event => {
      if (event.affectsConfiguration('fire')) return refresh();
    }),
  );
}

function deactivate() {
  return client?.stop();
}

module.exports = { activate, deactivate };
