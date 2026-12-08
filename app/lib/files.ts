/**
 * Pick a bank statement file (CSV, OFX, QFX) from the device.
 *
 * On the web the picker gives a real File; on iOS/Android a local URI.
 * Both become an `UploadFile` that `api.previewImport` knows how to send.
 * The 5 MB limit is checked here too, so a huge file fails before upload.
 */

import * as DocumentPicker from 'expo-document-picker';

import type { UploadFile } from './api';

export const MAX_STATEMENT_BYTES = 5 * 1024 * 1024;

export class FileTooLargeError extends Error {}

export async function pickStatement(): Promise<UploadFile | null> {
  const result = await DocumentPicker.getDocumentAsync({
    // Banks label these files inconsistently, so accept everything and let
    // the API recognise the content.
    type: '*/*',
    copyToCacheDirectory: true,
    multiple: false,
  });
  if (result.canceled || !result.assets?.length) return null;
  const asset = result.assets[0];
  if ((asset.size ?? asset.file?.size ?? 0) > MAX_STATEMENT_BYTES) throw new FileTooLargeError();
  if (asset.file) return { name: asset.name, blob: asset.file };
  return { name: asset.name, uri: asset.uri, type: asset.mimeType ?? 'application/octet-stream' };
}
