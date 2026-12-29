(() => {
    const api = new URL(document.currentScript.src).origin;

    const sessionId =
        localStorage.getItem("smartserve_session")
        || crypto.randomUUID();

    localStorage.setItem("smartserve_session", sessionId);

    const style = document.createElement("style");

    style.textContent = `
        #ss-button {
            position: fixed;
            bottom: 24px;
            right: 24px;
            background: #40e0d0;
            color: #101b45;
            border: none;
            border-radius: 50%;
            width: 64px;
            height: 64px;
            font-size: 28px;
            cursor: pointer;
            z-index: 99999;
            box-shadow: 0 5px 20px #0003;
        }

        #ss-chat {
            position: fixed;
            bottom: 100px;
            right: 24px;
            width: min(380px, calc(100vw - 48px));
            height: min(550px, calc(100vh - 120px));
            background: white;
            color: #172033;
            border-radius: 20px;
            box-shadow: 0 8px 35px #0003;
            display: none;
            flex-direction: column;
            overflow: hidden;
            font-family: Arial, sans-serif;
            text-align: right;
            z-index: 99999;
        }

        #ss-header {
            background: #101b45;
            color: white;
            padding: 18px;
        }

        #ss-status {
            color: #40e0d0;
            font-size: 13px;
        }

        #ss-messages {
            flex: 1;
            overflow-y: auto;
            padding: 12px;
            background: #f4f6fa;
        }

        .ss-message {
            padding: 12px;
            margin: 8px 0;
            border-radius: 14px;
            white-space: pre-wrap;
            overflow-wrap: anywhere;
            font-size: 14px;
            line-height: 1.6;
        }

        .ss-bot {
            background: white;
            color: #172033;
        }

        .ss-user {
            background: #101b45;
            color: white;
            margin-left: 35px;
        }

        .ss-staff {
            background: #d4fff5;
            color: #101b45;
            border: 1px solid #90dfd1;
        }

        .ss-source {
            background: #e8fffc;
            color: #101b45;
            font-size: 11px;
            border-radius: 8px;
            padding: 5px;
            margin-top: 5px;
            display: block;
        }

        #ss-quick {
            display: flex;
            flex-wrap: wrap;
            padding: 8px;
            gap: 5px;
        }

        #ss-quick button {
            background: #e8fffc;
            color: #101b45;
            border: 1px solid #18b8ac;
            border-radius: 15px;
            padding: 7px;
            cursor: pointer;
        }

        #ss-form {
            display: flex;
            gap: 8px;
            padding: 12px;
            border-top: 1px solid #eee;
        }

        #ss-input {
            flex: 1;
            min-width: 0;
            padding: 10px;
            border: 1px solid #ddd;
            border-radius: 12px;
        }

        #ss-send {
            background: #101b45;
            color: white;
            border: none;
            border-radius: 12px;
            padding: 12px;
            cursor: pointer;
        }

        #ss-notice {
            color: #ad5500;
            font-size: 12px;
            padding: 0 12px;
        }
    `;

    document.head.appendChild(style);

    const container = document.createElement("div");

    container.innerHTML = `
        <button id="ss-button">💬</button>

        <div id="ss-chat">
            <div id="ss-header">
                <strong>SmartServe AI</strong>
                <br>
                <span id="ss-status">AI Customer Support</span>
            </div>

            <div id="ss-messages"></div>

            <div id="ss-quick">
                <button>الخدمات</button>
                <button>الأسعار</button>
                <button>حجز موعد</button>
                <button>التحدث مع موظف</button>
            </div>

            
        <div id="ss-actions" style="display:none; gap:8px; padding:10px;">
            <button id="ss-confirm">تأكيد العملية</button>
            <button id="ss-reject">رفض العملية</button>
        </div>

        <div id="ss-notice"></div>
        

            <form id="ss-form">
                <input id="ss-input" dir="auto"
                       placeholder="اكتب رسالتك...">
                <button id="ss-send">إرسال</button>
            </form>
        </div>
    `;

    document.body.appendChild(container);

    const el = id => document.getElementById(id);

    const chat = el("ss-chat");
    const messages = el("ss-messages");
    const input = el("ss-input");

    let busy = false;
    let syncing = false;
    let signature = null;

    function addMessage(text, role) {
        const message = document.createElement("div");

        message.className = "ss-message ss-" + role;
        message.dir = "auto";

        const parts = text.split(
            /\n+\*\*(?:المصادر|Sources):\*\*\s*/i
        );

        message.textContent =
            (role === "staff" ? "فريق الدعم:\n" : "")
            + parts[0];

        if (parts[1]) {
            parts[1].split("\n").forEach(source => {
                if (!source.trim()) return;

                const badge = document.createElement("span");
                badge.className = "ss-source";
                badge.textContent = source;
                message.appendChild(badge);
            });
        }

        messages.appendChild(message);
        messages.scrollTop = messages.scrollHeight;

        return message;
    }

    function updateStatus(status, pending = false) {
        const labels = {
            bot: "AI Customer Support",
            waiting_human: "بانتظار رد فريق الدعم",
            human: "أنت تتحدث الآن مع فريق الدعم",
            closed: "المحادثة مغلقة"
        };

        el("ss-status").textContent =
            labels[status] || labels.bot;

        el("ss-quick").style.display =
            status === "bot" ? "flex" : "none";

        el("ss-actions").style.display =
            status === "bot" && pending ? "flex" : "none";
    }

    async function syncHistory() {
        if (busy || syncing) return;

        syncing = true;

        try {
            const response = await fetch(
                api + "/api/web/session/" + sessionId,
                {cache: "no-store"}
            );

            if (!response.ok) return;

            const data = await response.json();

            if (busy) return;

            updateStatus(data.status, data.pending_confirmation);

            const key = JSON.stringify(data.messages);

            if (key === signature) return;

            signature = key;
            messages.replaceChildren();

            if (!data.messages.length) {
                addMessage(
                    "أهلاً بك في SmartServe AI! كيف يمكنني مساعدتك؟",
                    "bot"
                );
            }

            data.messages.forEach(m => {
                const role =
                    m.role === "user" ? "user" :
                    m.role === "staff" ? "staff" : "bot";

                addMessage(m.content, role);
            });

        } catch (error) {
            // Retry on the next update.
        } finally {
            syncing = false;
        }
    }

    el("ss-button").onclick = () => {
        chat.style.display =
            chat.style.display === "flex"
                ? "none" : "flex";

        if (chat.style.display === "flex") {
            syncHistory();
        }
    };

    async function sendMessage(text, action = "message") {
        if (!text.trim() || busy) return;

        busy = true;
        input.value = "";
        el("ss-notice").textContent = "";

        addMessage(text, "user");

        const waiting = addMessage("يرجى الانتظار...", "bot");

        try {
            const response = await fetch(
                api + "/api/chat",
                {
                    method: "POST",
                    headers: {
                        "Content-Type": "application/json"
                    },
                    body: JSON.stringify({
                        conversation_id: sessionId,
                        channel: "web",
                        text: text,
                        action: action
                    })
                }
            );

            if (response.status === 429) {
    const data = await response.json();
    waiting.remove();
    el("ss-notice").textContent = data.reply;
    return;
}

if (!response.ok) throw new Error();

            const data = await response.json();

            waiting.remove();

            if (data.reply) {
                addMessage(data.reply, "bot");
            }

            updateStatus(data.status, data.pending_confirmation);

        } catch (error) {
            waiting.remove();

            el("ss-notice").textContent =
                "حدث خطأ مؤقت، يرجى المحاولة مجدداً.";

        } finally {
            busy = false;
            signature = null;
            syncHistory();
        }
    }

    
    el("ss-confirm").onclick = () =>
        sendMessage("تأكيد العملية", "confirm");

    el("ss-reject").onclick = () =>
        sendMessage("رفض العملية", "reject");

    el("ss-form").onsubmit = event => {
        event.preventDefault();
        sendMessage(input.value);
    };

    document.querySelectorAll("#ss-quick button")
        .forEach(button => {
            button.onclick = () =>
                sendMessage(button.textContent);
        });

    setInterval(() => {
        if (chat.style.display === "flex") {
            syncHistory();
        }
    }, 3000);

})();