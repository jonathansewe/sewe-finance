/**
 * Take a receipt photo, or pick one from the library (SPEC 7.4).
 *
 * expo-image-picker does both: on a phone it opens the camera or photo
 * library; in a desktop browser "camera" falls back to the file chooser.
 * The 10 MB limit (same as the API's) is checked here, before uploading.
 */

import * as ImagePicker from 'expo-image-picker';

import type { UploadFile } from './api';

export const MAX_PHOTO_BYTES = 10 * 1024 * 1024;

export class PhotoTooLargeError extends Error {}
export class PhotoPermissionError extends Error {}

export type PickedPhoto = { file: UploadFile; previewUri: string };

export async function pickPhoto(source: 'camera' | 'library'): Promise<PickedPhoto | null> {
  const options: ImagePicker.ImagePickerOptions = {
    mediaTypes: ['images'],
    quality: 0.8, // a receipt stays readable well below full quality
    allowsEditing: false,
  };
  let result: ImagePicker.ImagePickerResult;
  if (source === 'camera') {
    const permission = await ImagePicker.requestCameraPermissionsAsync();
    if (!permission.granted) throw new PhotoPermissionError();
    result = await ImagePicker.launchCameraAsync(options);
  } else {
    result = await ImagePicker.launchImageLibraryAsync(options);
  }
  if (result.canceled || !result.assets?.length) return null;
  const asset = result.assets[0];
  if ((asset.fileSize ?? asset.file?.size ?? 0) > MAX_PHOTO_BYTES) throw new PhotoTooLargeError();
  const name = asset.fileName ?? 'receipt.jpg';
  const file: UploadFile = asset.file
    ? { name, blob: asset.file }
    : { name, uri: asset.uri, type: asset.mimeType ?? 'image/jpeg' };
  return { file, previewUri: asset.uri };
}
