"""Use server-confirmed Drive writes instead of relying on a runtime's local cache."""
import hashlib
import io
import mimetypes


class DriveStore:
    def __init__(self, service, folder_name):
        self.api = service.files()
        mime = "application/vnd.google-apps.folder"
        folders = self.find(f"'root' in parents and name = '{folder_name}' and mimeType = '{mime}'")
        if len(folders) > 1:
            raise RuntimeError("Multiple output folders with the same name. Keep one in My Drive.")
        folder = folders[0] if folders else self.api.create(
            body={"name": folder_name, "mimeType": mime, "parents": ["root"]},
            fields="id").execute()
        self.folder = folder["id"]
        self.files = {}
        for entry in self.find(f"'{self.folder}' in parents"):
            self.files.setdefault(entry["name"], entry)

    def find(self, query):
        entries, token = [], None
        while True:
            page = self.api.list(q=query + " and trashed = false", spaces="drive",
                                 fields="nextPageToken, files(id,name,md5Checksum)",
                                 orderBy="modifiedTime desc", pageSize=1000,
                                 pageToken=token).execute(num_retries=3)
            entries.extend(page.get("files", []))
            token = page.get("nextPageToken")
            if not token:
                return entries

    def read(self, name):
        file = self.files[name]
        data = self.api.get_media(fileId=file["id"]).execute(num_retries=3)
        if hashlib.md5(data).hexdigest() != file["md5Checksum"]:
            raise RuntimeError(f"Drive checksum mismatch for {name}. Run again in a single session.")
        return data

    def write(self, name, data):
        from googleapiclient.http import MediaIoBaseUpload
        mime = mimetypes.guess_type(name)[0] or "application/octet-stream"
        media = MediaIoBaseUpload(io.BytesIO(data), mimetype=mime)
        opts = dict(media_body=media, fields="id,name,md5Checksum")
        if name in self.files:
            request = self.api.update(fileId=self.files[name]["id"], **opts)
        else:
            request = self.api.create(body=dict(name=name, parents=[self.folder]), **opts)
        entry = request.execute(num_retries=3)
        if entry["md5Checksum"] != hashlib.md5(data).hexdigest():
            raise RuntimeError("Drive did not confirm the expected file. Stopped before the next case.")
        self.files[name] = entry
        return entry["md5Checksum"]

    def optional_checkpoint(self, destination):
        from googleapiclient.http import MediaIoBaseDownload
        files = self.find("'root' in parents and name = 'DiffBrush-ckpt.pt'")
        if not files:
            return
        print("Copying the existing DiffBrush checkpoint from My Drive.")
        destination.parent.mkdir(exist_ok=True, parents=True)
        with destination.open("wb") as stream:
            download = MediaIoBaseDownload(stream, self.api.get_media(fileId=files[0]["id"]),
                                           chunksize=32 * 1024**2)
            done = False
            while not done:
                _, done = download.next_chunk(num_retries=3)
        # setup_models verifies SHA-256 before loading any weights.
