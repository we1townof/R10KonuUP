"""CustomTkinter arayüz."""

from __future__ import annotations

import threading
from typing import Any, Callable, Optional

import customtkinter as ctk

import storage


class App(ctk.CTk):
    def __init__(
        self,
        on_login: Callable[[], None],
        on_save_session: Callable[[], int],
        on_close: Callable[[], None],
    ) -> None:
        super().__init__()
        self.on_login = on_login
        self.on_save_session = on_save_session
        self.on_close = on_close

        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")

        self.title("R10 Konu UP")
        self.geometry("920x720")
        self.minsize(800, 600)

        self._jobs: list[dict[str, Any]] = []
        self._edit_id: Optional[str] = None
        self._edit_link_rows: list[tuple[ctk.CTkEntry, ctk.CTkEntry]] = []

        self._build()
        self.protocol("WM_DELETE_WINDOW", self._handle_close)
        self.refresh_jobs()
        self.add_log("Masaüstü uygulaması başlatıldı", "success")

    # —— UI build ——
    def _build(self) -> None:
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(3, weight=1)
        self.grid_rowconfigure(4, weight=1)

        header = ctk.CTkFrame(self, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", padx=20, pady=(16, 8))
        ctk.CTkLabel(header, text="R10 Konu UP", font=ctk.CTkFont(size=26, weight="bold")).pack()
        ctk.CTkLabel(header, text="Masaüstü Otomatik Tıklayıcı", text_color="gray70").pack()
        login_row = ctk.CTkFrame(header, fg_color="transparent")
        login_row.pack(pady=(12, 0))
        ctk.CTkButton(
            login_row,
            text="R10'a Giriş Yap",
            command=self._login_clicked,
            height=36,
            width=180,
        ).pack(side="left", padx=(0, 8))
        ctk.CTkButton(
            login_row,
            text="Oturumu Kaydet (Chrome kapanır)",
            command=self._save_session_clicked,
            height=36,
            width=240,
            fg_color="#047857",
            hover_color="#065f46",
        ).pack(side="left")
        ctk.CTkLabel(
            header,
            text="Giriş → Oturumu Kaydet (tüm çerezler + aynı Chrome profili) → headless UP",
            text_color="gray70",
        ).pack(pady=(6, 0))

        # Add form
        form = ctk.CTkFrame(self)
        form.grid(row=1, column=0, sticky="ew", padx=20, pady=8)
        form.grid_columnconfigure(0, weight=2)
        form.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(form, text="Yeni Grup / Görev Ekle", font=ctk.CTkFont(size=16, weight="bold")).grid(
            row=0, column=0, columnspan=2, sticky="w", padx=12, pady=(12, 8)
        )

        self.group_name = ctk.CTkEntry(form, placeholder_text="Grup adı (örn: SEO Konularım)")
        self.group_name.grid(row=1, column=0, sticky="ew", padx=(12, 6), pady=4)
        self.interval = ctk.CTkEntry(form, placeholder_text="Aralık (dk)")
        self.interval.insert(0, "120")
        self.interval.grid(row=1, column=1, sticky="ew", padx=(6, 12), pady=4)

        ctk.CTkLabel(form, text="Konu linkleri (gruptan rastgele biri seçilir)").grid(
            row=2, column=0, columnspan=2, sticky="w", padx=12, pady=(8, 4)
        )

        self.links_frame = ctk.CTkScrollableFrame(form, height=120)
        self.links_frame.grid(row=3, column=0, columnspan=2, sticky="ew", padx=12, pady=4)
        self._link_rows: list[tuple[ctk.CTkEntry, ctk.CTkEntry]] = []
        self._add_link_row()

        btns = ctk.CTkFrame(form, fg_color="transparent")
        btns.grid(row=4, column=0, columnspan=2, sticky="ew", padx=12, pady=(4, 12))
        ctk.CTkButton(btns, text="+ Yeni Konu Ekle", width=140, command=self._add_link_row).pack(side="left")
        ctk.CTkButton(btns, text="Grubu Kaydet", command=self._save_group).pack(side="right")

        # Jobs table
        jobs_panel = ctk.CTkFrame(self)
        jobs_panel.grid(row=3, column=0, sticky="nsew", padx=20, pady=8)
        jobs_panel.grid_columnconfigure(0, weight=1)
        jobs_panel.grid_rowconfigure(1, weight=1)
        ctk.CTkLabel(jobs_panel, text="Aktif Gruplar", font=ctk.CTkFont(size=16, weight="bold")).grid(
            row=0, column=0, sticky="w", padx=12, pady=(12, 4)
        )
        self.jobs_box = ctk.CTkScrollableFrame(jobs_panel)
        self.jobs_box.grid(row=1, column=0, sticky="nsew", padx=12, pady=(4, 12))

        # Logs
        logs_panel = ctk.CTkFrame(self)
        logs_panel.grid(row=4, column=0, sticky="nsew", padx=20, pady=(8, 16))
        logs_panel.grid_columnconfigure(0, weight=1)
        logs_panel.grid_rowconfigure(1, weight=1)
        ctk.CTkLabel(logs_panel, text="Son Olaylar", font=ctk.CTkFont(size=16, weight="bold")).grid(
            row=0, column=0, sticky="w", padx=12, pady=(12, 4)
        )
        self.logs_box = ctk.CTkTextbox(logs_panel, height=140)
        self.logs_box.grid(row=1, column=0, sticky="nsew", padx=12, pady=(4, 12))
        self.logs_box.configure(state="disabled")

        # Edit dialog (hidden toplevel)
        self.edit_win: Optional[ctk.CTkToplevel] = None

    def _add_link_row(self, label: str = "", url: str = "", parent: Optional[ctk.CTkScrollableFrame] = None) -> None:
        frame = parent or self.links_frame
        row = ctk.CTkFrame(frame, fg_color="transparent")
        row.pack(fill="x", pady=2)
        e_label = ctk.CTkEntry(row, placeholder_text="Konu ismi", width=200)
        e_url = ctk.CTkEntry(row, placeholder_text="Tam UP URL'si")
        if label:
            e_label.insert(0, label)
        if url:
            e_url.insert(0, url)
        e_label.pack(side="left", padx=(0, 6))
        e_url.pack(side="left", fill="x", expand=True, padx=(0, 6))

        target_list = self._link_rows if parent is None else self._edit_link_rows

        def remove() -> None:
            if len(target_list) <= 1:
                return
            for i, (a, b) in enumerate(target_list):
                if a is e_label and b is e_url:
                    target_list.pop(i)
                    break
            row.destroy()

        ctk.CTkButton(row, text="✕", width=32, command=remove).pack(side="right")
        target_list.append((e_label, e_url))

    def _collect_links(self, rows: list[tuple[ctk.CTkEntry, ctk.CTkEntry]]) -> list[dict[str, str]]:
        urls = []
        for e_label, e_url in rows:
            label = e_label.get().strip()
            url = e_url.get().strip()
            if label and url:
                urls.append({"label": label, "url": url})
        return urls

    def _save_group(self) -> None:
        name = self.group_name.get().strip()
        try:
            interval = int(self.interval.get().strip())
        except ValueError:
            self.add_log("Aralık sayı olmalı", "error")
            return
        urls = self._collect_links(self._link_rows)
        if not name:
            self.add_log("Grup adı gerekli", "error")
            return
        if not urls:
            self.add_log("En az 1 geçerli link ekleyin", "error")
            return
        storage.add_job({"name": name, "interval": interval, "urls": urls})
        self.add_log(f"Yeni grup eklendi: {name} ({len(urls)} link)", "success")
        self.group_name.delete(0, "end")
        self.interval.delete(0, "end")
        self.interval.insert(0, "120")
        for child in self.links_frame.winfo_children():
            child.destroy()
        self._link_rows.clear()
        self._add_link_row()
        self.refresh_jobs()

    def refresh_jobs(self, jobs: Optional[list[dict[str, Any]]] = None) -> None:
        self._jobs = jobs if jobs is not None else storage.load_jobs()
        for child in self.jobs_box.winfo_children():
            child.destroy()

        if not self._jobs:
            ctk.CTkLabel(self.jobs_box, text="Henüz eklenmiş bir grup bulunmuyor.").pack(pady=20)
            return

        header = ctk.CTkFrame(self.jobs_box, fg_color="transparent")
        header.pack(fill="x", pady=(0, 6))
        for text, w in (("Grup Adı", 180), ("Link", 60), ("Aralık", 70), ("Son İstek", 180), ("İşlem", 160)):
            ctk.CTkLabel(header, text=text, width=w, anchor="w", font=ctk.CTkFont(weight="bold")).pack(
                side="left", padx=4
            )

        for job in self._jobs:
            row = ctk.CTkFrame(self.jobs_box)
            row.pack(fill="x", pady=3)
            last = job.get("lastRun") or 0
            last_txt = "Hiç çalışmadı"
            if last:
                import datetime

                last_txt = datetime.datetime.fromtimestamp(last / 1000).strftime("%d.%m.%Y %H:%M:%S")

            ctk.CTkLabel(row, text=job.get("name") or "İsimsiz", width=180, anchor="w").pack(side="left", padx=4)
            ctk.CTkLabel(row, text=str(len(job.get("urls") or [])), width=60, anchor="w").pack(side="left", padx=4)
            ctk.CTkLabel(row, text=f"{job.get('interval')} DK", width=70, anchor="w").pack(side="left", padx=4)
            ctk.CTkLabel(row, text=last_txt, width=180, anchor="w").pack(side="left", padx=4)

            actions = ctk.CTkFrame(row, fg_color="transparent")
            actions.pack(side="left", padx=4)
            jid = job["id"]
            ctk.CTkButton(actions, text="Düzenle", width=70, command=lambda i=jid: self._open_edit(i)).pack(
                side="left", padx=2
            )
            ctk.CTkButton(
                actions,
                text="Sil",
                width=50,
                fg_color="#b91c1c",
                hover_color="#991b1b",
                command=lambda i=jid: self._delete(i),
            ).pack(side="left", padx=2)

    def _delete(self, job_id: str) -> None:
        storage.delete_job(job_id)
        self.add_log("Grup silindi", "info")
        self.refresh_jobs()

    def _open_edit(self, job_id: str) -> None:
        job = next((j for j in self._jobs if j.get("id") == job_id), None)
        if not job:
            return
        if self.edit_win is not None and self.edit_win.winfo_exists():
            self.edit_win.destroy()

        self._edit_id = job_id
        self._edit_link_rows = []
        win = ctk.CTkToplevel(self)
        win.title("Grubu Düzenle")
        win.geometry("640x420")
        win.transient(self)
        win.grab_set()
        self.edit_win = win

        ctk.CTkLabel(win, text="Grubu Düzenle", font=ctk.CTkFont(size=18, weight="bold")).pack(
            anchor="w", padx=16, pady=(16, 8)
        )

        top = ctk.CTkFrame(win, fg_color="transparent")
        top.pack(fill="x", padx=16)
        self.edit_name = ctk.CTkEntry(top, placeholder_text="Grup adı")
        self.edit_name.insert(0, job.get("name") or "")
        self.edit_name.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.edit_interval = ctk.CTkEntry(top, width=100, placeholder_text="dk")
        self.edit_interval.insert(0, str(job.get("interval") or 120))
        self.edit_interval.pack(side="left")

        self.edit_links = ctk.CTkScrollableFrame(win, height=220)
        self.edit_links.pack(fill="both", expand=True, padx=16, pady=8)
        for u in job.get("urls") or []:
            if isinstance(u, str):
                self._add_link_row("", u, parent=self.edit_links)
            else:
                self._add_link_row(u.get("label", ""), u.get("url", ""), parent=self.edit_links)
        if not self._edit_link_rows:
            self._add_link_row(parent=self.edit_links)

        bar = ctk.CTkFrame(win, fg_color="transparent")
        bar.pack(fill="x", padx=16, pady=(0, 16))
        ctk.CTkButton(bar, text="+ Konu Ekle", command=lambda: self._add_link_row(parent=self.edit_links)).pack(
            side="left"
        )
        ctk.CTkButton(bar, text="Kaydet", command=self._save_edit).pack(side="right")

    def _save_edit(self) -> None:
        if not self._edit_id:
            return
        try:
            interval = int(self.edit_interval.get().strip())
        except ValueError:
            self.add_log("Aralık sayı olmalı", "error")
            return
        urls = self._collect_links(self._edit_link_rows)
        name = self.edit_name.get().strip()
        if not name or not urls:
            self.add_log("İsim ve en az 1 link gerekli", "error")
            return
        storage.update_job({"id": self._edit_id, "name": name, "interval": interval, "urls": urls})
        self.add_log(f"Grup güncellendi: {name}", "success")
        if self.edit_win is not None:
            self.edit_win.destroy()
            self.edit_win = None
        self.refresh_jobs()

    def _login_clicked(self) -> None:
        self.add_log("R10 giriş penceresi açılıyor...", "info")

        def run() -> None:
            try:
                self.on_login()
            except Exception as exc:
                self.ui_log(f"Giriş açılamadı: {exc}", "error")

        threading.Thread(target=run, name="login-btn", daemon=True).start()

    def _save_session_clicked(self) -> None:
        self.add_log("Oturum çerezleri kaydediliyor...", "info")

        def run() -> None:
            try:
                n = self.on_save_session()
                self.ui_log(
                    f"Oturum kaydedildi ({n} çerez, tüm alanlar). "
                    "Aynı Chrome profili ile headless UP hazır.",
                    "success",
                )
            except Exception as exc:
                self.ui_log(f"Oturum kaydedilemedi: {exc}", "error")

        threading.Thread(target=run, name="save-session", daemon=True).start()

    def add_log(self, message: str, _type: str = "info") -> None:
        import datetime

        stamp = datetime.datetime.now().strftime("%H:%M:%S")
        self.logs_box.configure(state="normal")
        self.logs_box.insert("1.0", f"[{stamp}] {message}\n")
        # keep ~50 lines
        content = self.logs_box.get("1.0", "end").splitlines()
        if len(content) > 50:
            self.logs_box.delete("1.0", "end")
            self.logs_box.insert("1.0", "\n".join(content[:50]) + "\n")
        self.logs_box.configure(state="disabled")

    def ui_log(self, message: str, type_: str = "info") -> None:
        self.after(0, lambda: self.add_log(message, type_))

    def ui_jobs(self, jobs: list[dict[str, Any]]) -> None:
        self.after(0, lambda: self.refresh_jobs(jobs))

    def _handle_close(self) -> None:
        self.on_close()
        self.destroy()
