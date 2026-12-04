/* VoiceSeva (HYPERION) - Frontend Logic */

document.addEventListener("DOMContentLoaded", () => {
    setupMobileNav();
    animateCountUps();

    const page = document.body.dataset.page;
    if (page === "complaint") {
        initComplaintPage();
    } else if (page === "dashboard") {
        initDashboardPage();
    } else if (page === "details") {
        initDetailsPage();
    }
});

function animateCountUps() {
    const prefersReduced = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (prefersReduced) return;

    document.querySelectorAll(".count-up").forEach((el) => {
        const target = parseInt(el.dataset.target || el.textContent, 10);
        if (Number.isNaN(target) || target <= 0) return;
        const duration = 380;
        const startTime = performance.now();
        function step(now) {
            const progress = Math.min((now - startTime) / duration, 1);
            el.textContent = String(Math.round(target * progress));
            if (progress < 1) {
                requestAnimationFrame(step);
            }
        }
        requestAnimationFrame(step);
    });
}

function setupMobileNav() {
    const navToggle = document.getElementById("navToggle");
    const navLinks = document.getElementById("navLinks");
    if (!navToggle || !navLinks) return;

    navToggle.addEventListener("click", () => {
        navLinks.classList.toggle("open");
    });
}

/* ==========================================================================
   1. SUBMIT COMPLAINT PAGE (Browser Web Speech + Google Translation + Submit)
   ========================================================================== */
function initComplaintPage() {
    const citizenNameEl = document.getElementById("citizenName");
    const locationInputEl = document.getElementById("locationInput");
    const latitudeInputEl = document.getElementById("latitudeInput");
    const longitudeInputEl = document.getElementById("longitudeInput");
    const captureLocationBtn = document.getElementById("captureLocationBtn");
    const gpsStatusBadge = document.getElementById("gpsStatusBadge");
    const contactInfoEl = document.getElementById("contactInfo");
    const languageSelect = document.getElementById("languageSelect");
    const speechCodeBadge = document.getElementById("speechCodeBadge");
    const speechProviderBadge = document.getElementById("speechProviderBadge");
    const speechBanner = document.getElementById("speechSupportBanner");
    const micToggleBtn = document.getElementById("micToggleBtn");
    const startRecordBtn = document.getElementById("startRecordBtn");
    const stopRecordBtn = document.getElementById("stopRecordBtn");
    const clearTextBtn = document.getElementById("clearTextBtn");
    const loadSampleBtn = document.getElementById("loadSampleBtn");
    const voiceStatusTitle = document.getElementById("voiceStatusTitle");
    const voiceStatusSub = document.getElementById("voiceStatusSub");
    const audioPreviewBox = document.getElementById("audioPreviewBox");
    const audioPlayback = document.getElementById("audioPlayback");
    const originalTextEl = document.getElementById("originalText");
    const englishTranslationEl = document.getElementById("englishTranslation");
    const translateBtn = document.getElementById("translateBtn");
    const translationNotice = document.getElementById("translationNotice");
    const previewCategory = document.getElementById("previewCategory");
    const previewOriginalUrgency = document.getElementById("previewOriginalUrgency");
    const previewSimilarCount = document.getElementById("previewSimilarCount");
    const previewUrgency = document.getElementById("previewUrgency");
    const previewDepartment = document.getElementById("previewDepartment");
    const previewReason = document.getElementById("previewReason");
    const complaintForm = document.getElementById("complaintForm");
    const submitBtn = document.getElementById("submitBtn");
    const formErrorBanner = document.getElementById("formErrorBanner");
    const successCard = document.getElementById("successCard");
    const submitAnotherBtn = document.getElementById("submitAnotherBtn");

    const DEMO_SAMPLES = {
        Kannada: "ನಮ್ಮ ಬೀದಿಯಲ್ಲಿ ವಿದ್ಯುತ್ ತಂತಿ ರಸ್ತೆಯ ಮೇಲೆ ಬಿದ್ದಿದೆ. ದಯವಿಟ್ಟು ತಕ್ಷಣ ಸರಿಪಡಿಸಿ.",
        Telugu: "మా వీధిలో తాగునీటి పైపు పగిలి నీరు వృథాగా పోతోంది. దయచేసి వెంటనే మరమ్మతు చేయండి.",
        Tamil: "எங்கள் தெருவில் மின் கம்பி அறுந்து சாலையில் விழுந்துள்ளது. உடனடியாக சரி செய்யவும்.",
        Hindi: "हमारी गली में बिजली का तार टूटकर सड़क पर गिर गया है। कृपया तुरंत कार्रवाई करें।",
        English: "An electric wire has fallen on the road near our house and sparks are visible. Please send emergency help immediately."
    };

    let recognition = null;
    let isRecording = false;
    let recognitionActive = false;
    let pendingAutoTranslate = false;
    let committedText = "";
    let mediaRecorder = null;
    let audioChunks = [];
    let activeStream = null;
    let currentSpeechProvider = "Manual Entry";
    let currentTranslationSource = "Manual Translation";
    let currentTranslationStatus = "Manual Entered";
    let classifyTimer = null;
    let isTranslating = false;
    let isSubmitting = false;

    if (speechProviderBadge) {
        speechProviderBadge.textContent = "Browser Web Speech API";
    }

    const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    const isSpeechSupported = Boolean(SpeechRecognition);
    const hasMediaRecorder = Boolean(navigator.mediaDevices && navigator.mediaDevices.getUserMedia && typeof MediaRecorder !== "undefined");

    function getSelectedSpeechCode() {
        const option = languageSelect.options[languageSelect.selectedIndex];
        return option ? option.dataset.speechCode : "en-IN";
    }

    function updateLanguageDisplay() {
        const langName = languageSelect.value;
        const speechCode = getSelectedSpeechCode();
        speechCodeBadge.textContent = `Speech code: ${speechCode}`;
        if (recognition) {
            recognition.lang = speechCode;
        }
        if (!isRecording && (isSpeechSupported || hasMediaRecorder)) {
            voiceStatusSub.textContent = `Ready to recognize ${langName} (${speechCode}). Click Start Recording and speak clearly.`;
        }
    }

    if (isSpeechSupported || hasMediaRecorder) {
        showNotice(
            speechBanner,
            "alert-info",
            "Speak in your regional language using Start Recording, upload an audio clip, or type directly below.",
            "Voice Input Ready: "
        );
    } else {
        showNotice(
            speechBanner,
            "alert-warning",
            "Browser microphone/speech APIs are unavailable here. You can upload an audio clip or type your complaint manually below.",
            "Manual / Upload Mode: "
        );
        micToggleBtn.disabled = true;
        startRecordBtn.disabled = true;
        stopRecordBtn.disabled = true;
    }

    updateLanguageDisplay();

    languageSelect.addEventListener("change", updateLanguageDisplay);

    function setRecordingUI(active) {
        isRecording = active;
        micToggleBtn.classList.toggle("recording", active);
        startRecordBtn.disabled = active || (!isSpeechSupported && !hasMediaRecorder);
        stopRecordBtn.disabled = !active;
        languageSelect.disabled = active;
    }

    async function startAudioRecorder() {
        if (!hasMediaRecorder) return;
        try {
            activeStream = await navigator.mediaDevices.getUserMedia({ audio: true });
            audioChunks = [];
            mediaRecorder = new MediaRecorder(activeStream);
            mediaRecorder.ondataavailable = (event) => {
                if (event.data && event.data.size > 0) {
                    audioChunks.push(event.data);
                }
            };
            mediaRecorder.onstop = async () => {
                if (audioChunks.length > 0) {
                    const blob = new Blob(audioChunks, { type: "audio/webm" });
                    const url = URL.createObjectURL(blob);
                    audioPlayback.src = url;
                    audioPreviewBox.classList.remove("hidden");
                }
                voiceStatusTitle.textContent = "Recording stopped";
                voiceStatusSub.textContent = "Review or edit your complaint text below.";
                if (!recognitionActive && pendingAutoTranslate && originalTextEl.value.trim()) {
                    pendingAutoTranslate = false;
                    await translateComplaintText();
                }

                if (activeStream) {
                    activeStream.getTracks().forEach((t) => t.stop());
                    activeStream = null;
                }
            };
            mediaRecorder.start();
        } catch (_err) {
            // If mic permission is busy or denied, Web Speech API error handler informs user.
        }
    }

    function stopAudioRecorder() {
        if (mediaRecorder && mediaRecorder.state !== "inactive") {
            try {
                mediaRecorder.stop();
                return true;
            } catch (_err) {
                return false;
            }
        }
        return false;
    }

    function startVoiceRecording() {
        if (isRecording) return;
        setRecordingUI(true);
        committedText = originalTextEl.value.trim();
        voiceStatusTitle.textContent = `Listening in ${languageSelect.value}...`;
        voiceStatusSub.textContent = "Speak clearly into your microphone. Click Stop Recording when finished.";

        startAudioRecorder();

        if (isSpeechSupported) {
            recognition = new SpeechRecognition();
            recognition.lang = getSelectedSpeechCode();
            recognition.continuous = true;
            recognition.interimResults = true;

            recognition.onresult = (event) => {
                let interimTranscript = "";
                let newFinal = "";

                for (let i = event.resultIndex; i < event.results.length; i += 1) {
                    const transcript = event.results[i][0].transcript;
                    if (event.results[i].isFinal) {
                        newFinal += `${transcript} `;
                    } else {
                        interimTranscript += transcript;
                    }
                }

                if (newFinal) {
                    committedText = `${committedText} ${newFinal}`.trim();
                    currentSpeechProvider = "Browser Web Speech API";
                }
                originalTextEl.value = `${committedText} ${interimTranscript}`.trim();
                scheduleClassificationPreview();
            };

            recognition.onerror = (event) => {
                if (event.error === "not-allowed") {
                    voiceStatusTitle.textContent = "Microphone access denied";
                    voiceStatusSub.textContent = "Allow microphone permission in Chrome or type your complaint manually.";
                }
            };

            recognition.onend = () => {
                recognitionActive = false;
                if (isRecording && (!mediaRecorder || mediaRecorder.state === "inactive")) {
                    setRecordingUI(false);
                }
                if (pendingAutoTranslate && originalTextEl.value.trim()) {
                    pendingAutoTranslate = false;
                    translateComplaintText();
                }
            };

            try {
                recognitionActive = true;
                recognition.start();
            } catch (_err) {
                recognitionActive = false;
            }
        }
    }

    function stopVoiceRecording(autoTranslate = true) {
        if (!isRecording) return;
        setRecordingUI(false);
        pendingAutoTranslate = autoTranslate;

        if (recognition && recognitionActive) {
            try {
                recognition.stop();
            } catch (_err) {
                recognitionActive = false;
            }
        }

        const recorderStopped = stopAudioRecorder();
        if (!recorderStopped && !recognitionActive) {
            voiceStatusTitle.textContent = "Recording stopped";
            voiceStatusSub.textContent = "Review or edit your complaint text below.";
            if (pendingAutoTranslate && originalTextEl.value.trim()) {
                pendingAutoTranslate = false;
                translateComplaintText();
            }
        }
    }

    micToggleBtn.addEventListener("click", () => {
        if (isRecording) {
            stopVoiceRecording();
        } else {
            startVoiceRecording();
        }
    });

    startRecordBtn.addEventListener("click", startVoiceRecording);
    stopRecordBtn.addEventListener("click", () => stopVoiceRecording(true));

    if (captureLocationBtn) {
        captureLocationBtn.addEventListener("click", () => {
            if (!navigator.geolocation) {
                gpsStatusBadge.className = "badge badge-medium";
                gpsStatusBadge.textContent = "GPS Unavailable — Enter Locality Manually";
                return;
            }
            captureLocationBtn.disabled = true;
            captureLocationBtn.textContent = "Getting GPS...";
            navigator.geolocation.getCurrentPosition(
                (pos) => {
                    const lat = pos.coords.latitude.toFixed(6);
                    const lon = pos.coords.longitude.toFixed(6);
                    latitudeInputEl.value = lat;
                    longitudeInputEl.value = lon;
                    gpsStatusBadge.className = "badge badge-low";
                    gpsStatusBadge.textContent = "GPS Captured";
                    if (!locationInputEl.value.trim()) {
                        locationInputEl.placeholder = "GPS captured — optionally add street/area name too";
                    }
                    captureLocationBtn.disabled = false;
                    captureLocationBtn.textContent = "Location Captured";
                },
                (_err) => {
                    latitudeInputEl.value = "";
                    longitudeInputEl.value = "";
                    gpsStatusBadge.className = "badge badge-medium";
                    gpsStatusBadge.textContent = "Permission Denied — Using Manual Locality";
                    captureLocationBtn.disabled = false;
                    captureLocationBtn.textContent = "Use My Location (Optional)";
                },
                { enableHighAccuracy: false, timeout: 8000, maximumAge: 0 }
            );
        });
    }

    clearTextBtn.addEventListener("click", () => {
        if (isRecording) stopVoiceRecording(false);
        committedText = "";
        originalTextEl.value = "";
        englishTranslationEl.value = "";
        translationNotice.classList.add("hidden");
        audioPreviewBox.classList.add("hidden");
        formErrorBanner.classList.add("hidden");
        currentSpeechProvider = "Manual Entry";
        currentTranslationSource = "Manual Translation";
        currentTranslationStatus = "Manual Entered";
        resetPreviewBox();
    });

    loadSampleBtn.addEventListener("click", () => {
        const lang = languageSelect.value;
        originalTextEl.value = DEMO_SAMPLES[lang] || DEMO_SAMPLES.English;
        committedText = originalTextEl.value;
        currentSpeechProvider = "Demo Sample Input";
        translateComplaintText();
    });

    async function translateComplaintText() {
        if (isTranslating) return;
        const text = originalTextEl.value.trim();
        const language = languageSelect.value;

        if (!text) {
            showNotice(translationNotice, "alert-warning", "Please speak or enter your complaint text before translating.");
            return;
        }

        isTranslating = true;
        translateBtn.disabled = true;
        translateBtn.textContent = "Translating...";

        try {
            const response = await fetch("/api/translate", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ text, language })
            });
            const data = await response.json();

            if (!response.ok) {
                showNotice(translationNotice, "alert-danger", data.error || "Translation request failed.");
                return;
            }

            currentTranslationSource = data.provider || "Manual Translation";
            currentTranslationStatus = data.translation_status || "Completed";

            if (data.is_fallback) {
                const detail = data.error_detail ? ` (${data.error_detail})` : "";
                showNotice(
                    translationNotice,
                    "alert-warning",
                    `${data.message}${detail}`
                );
            } else {
                englishTranslationEl.value = data.translated_text;
                showNotice(
                    translationNotice,
                    "alert-success",
                    data.message
                );
            }
            scheduleClassificationPreview();
        } catch (_err) {
            currentTranslationSource = "Manual Translation";
            currentTranslationStatus = "Manual Required";
            showNotice(
                translationNotice,
                "alert-warning",
                "Automatic translation is unavailable. Please enter the English translation manually."
            );
        } finally {
            isTranslating = false;
            translateBtn.disabled = false;
            translateBtn.textContent = "Translate to English";
        }
    }

    translateBtn.addEventListener("click", translateComplaintText);

    function resetPreviewBox() {
        previewCategory.textContent = "Pending input";
        if (previewOriginalUrgency) {
            previewOriginalUrgency.textContent = "Pending";
            previewOriginalUrgency.className = "badge badge-lang";
        }
        if (previewSimilarCount) previewSimilarCount.textContent = "0";
        previewUrgency.textContent = "Pending input";
        previewUrgency.className = "badge badge-lang";
        previewDepartment.textContent = "Will be assigned automatically";
        previewReason.textContent = "Type or speak a complaint to preview urgency reasoning.";
    }

    function scheduleClassificationPreview() {
        clearTimeout(classifyTimer);
        classifyTimer = setTimeout(updateClassificationPreview, 300);
    }

    async function updateClassificationPreview() {
        const englishText = englishTranslationEl.value.trim();
        const originalText = originalTextEl.value.trim();

        if (!englishText && !originalText) {
            resetPreviewBox();
            return;
        }

        try {
            const response = await fetch("/api/classify", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({
                    english_text: englishText,
                    original_text: originalText,
                    location: locationInputEl.value.trim(),
                    translation_available: Boolean(englishText)
                })
            });
            if (!response.ok) return;
            const data = await response.json();

            previewCategory.textContent = data.category;
            if (previewOriginalUrgency) {
                const origU = data.original_urgency || data.urgency;
                previewOriginalUrgency.textContent = origU.toUpperCase();
                previewOriginalUrgency.className = `badge ${getUrgencyBadgeClass(origU)}`;
            }
            if (previewSimilarCount) {
                previewSimilarCount.textContent = `${data.similar_complaints_count || 0} in area`;
            }
            previewUrgency.textContent = data.urgency.toUpperCase();
            previewUrgency.className = `badge ${getUrgencyBadgeClass(data.urgency)}`;
            previewDepartment.textContent = data.assigned_department;
            previewReason.textContent = data.urgency_reason || "";
        } catch (_err) {
            // Keep UI quiet on transient preview errors
        }
    }

    locationInputEl.addEventListener("input", scheduleClassificationPreview);
    originalTextEl.addEventListener("input", scheduleClassificationPreview);
    englishTranslationEl.addEventListener("input", () => {
        if (englishTranslationEl.value.trim() && currentTranslationStatus === "Manual Required") {
            currentTranslationStatus = "Manual Entered";
            currentTranslationSource = "Manual Translation";
        }
        scheduleClassificationPreview();
    });

    complaintForm.addEventListener("submit", async (event) => {
        event.preventDefault();
        if (isSubmitting) return;
        formErrorBanner.classList.add("hidden");

        const payload = {
            citizen_name: citizenNameEl.value.trim() || "Anonymous Citizen",
            location: locationInputEl.value.trim() || "Not specified",
            latitude: latitudeInputEl ? latitudeInputEl.value : "",
            longitude: longitudeInputEl ? longitudeInputEl.value : "",
            contact_info: contactInfoEl.value.trim(),
            language: languageSelect.value,
            original_text: originalTextEl.value.trim(),
            english_translation: englishTranslationEl.value.trim(),
            translation_source: currentTranslationSource,
            translation_status: englishTranslationEl.value.trim() ? currentTranslationStatus : "",
            speech_provider: currentSpeechProvider
        };

        if (!payload.original_text) {
            showNotice(formErrorBanner, "alert-danger", "Please speak or type your complaint before submitting.");
            originalTextEl.focus();
            return;
        }

        isSubmitting = true;
        submitBtn.disabled = true;
        submitBtn.textContent = "Submitting...";

        try {
            const response = await fetch("/api/complaints", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify(payload)
            });
            const data = await response.json();

            if (!response.ok) {
                showNotice(formErrorBanner, "alert-danger", data.error || "Could not submit complaint.");
                return;
            }

            const c = data.complaint;
            const localizedEl = document.getElementById("successLocalizedMsg");
            if (localizedEl) {
                localizedEl.textContent = data.confirmation_message || "Your complaint has been successfully registered.";
            }
            document.getElementById("successComplaintIdBadge").textContent = c.complaint_id;
            document.getElementById("successIdText").textContent = c.complaint_id;
            document.getElementById("successDepartmentText").textContent = c.assigned_department;
            document.getElementById("successCategoryText").textContent = c.category;
            document.getElementById("successUrgencyText").textContent = `${c.urgency.toUpperCase()} (${c.urgency_reason})`;
            const statusLink = document.getElementById("successStatusLink");
            if (statusLink) {
                statusLink.href = data.status_url || "/citizen/dashboard";
            }

            successCard.classList.remove("hidden");
            successCard.scrollIntoView({ behavior: "smooth", block: "start" });
        } catch (_err) {
            showNotice(formErrorBanner, "alert-danger", "Network error while submitting complaint. Please try again.");
        } finally {
            isSubmitting = false;
            submitBtn.disabled = false;
            submitBtn.textContent = "Submit Complaint";
        }
    });

    submitAnotherBtn.addEventListener("click", () => {
        successCard.classList.add("hidden");
        clearTextBtn.click();
    });
}

/* ==========================================================================
   2. SMART ADMIN DASHBOARD (8 Stats, Notifications Polling, Search, Filters)
   ========================================================================== */
function initDashboardPage() {
    const notifBellBtn = document.getElementById("notifBellBtn");
    const notificationsPanel = document.getElementById("notificationsPanel");
    const toggleNotifPanelBtn = document.getElementById("toggleNotifPanelBtn");
    const markAllReadBtn = document.getElementById("markAllReadBtn");
    const notificationsList = document.getElementById("notificationsList");
    const notifUnreadBadge = document.getElementById("notifUnreadBadge");
    const notifHeaderCount = document.getElementById("notifHeaderCount");

    const filterSearch = document.getElementById("filterSearch");
    const filterUrgency = document.getElementById("filterUrgency");
    const filterCategory = document.getElementById("filterCategory");
    const filterLocation = document.getElementById("filterLocation");
    const filterDepartment = document.getElementById("filterDepartment");
    const filterStatus = document.getElementById("filterStatus");
    const filterDate = document.getElementById("filterDate");
    const filterSort = document.getElementById("filterSort");
    const resetFiltersBtn = document.getElementById("resetFiltersBtn");
    const tableBody = document.getElementById("complaintsTableBody");
    const countBadge = document.getElementById("complaintCountBadge");
    const recentGrid = document.getElementById("recentComplaintsGrid");

    let searchTimer = null;
    let lastTotalCount = Number(document.getElementById("statTotal").textContent || 0);

    function toggleNotifPanel(forceShow = null) {
        const shouldShow = forceShow !== null ? forceShow : notificationsPanel.classList.contains("hidden");
        notificationsPanel.classList.toggle("hidden", !shouldShow);
        toggleNotifPanelBtn.textContent = shouldShow ? "Hide Alerts" : "Show Alerts";
    }

    notifBellBtn.addEventListener("click", () => toggleNotifPanel());
    toggleNotifPanelBtn.addEventListener("click", () => toggleNotifPanel());

    async function loadNotifications() {
        try {
            const response = await fetch("/api/notifications");
            if (response.status === 401) {
                window.location.href = "/admin/login?next=/dashboard";
                return;
            }
            if (!response.ok) return;
            const data = await response.json();
            const unreadCount = data.unread_count || 0;
            notifUnreadBadge.textContent = unreadCount;
            notifHeaderCount.textContent = `${unreadCount} Unread`;
            renderNotifications(data.notifications || []);
        } catch (_err) {
            // Keep silent on background polling error
        }
    }

    function renderNotifications(items) {
        notificationsList.innerHTML = "";
        if (items.length === 0) {
            const empty = document.createElement("p");
            empty.className = "helper-text";
            empty.textContent = "No notifications yet. New alerts appear here automatically whenever a citizen submits a complaint.";
            notificationsList.appendChild(empty);
            return;
        }

        items.forEach((n) => {
            const card = document.createElement("div");
            card.className = `notif-item ${n.is_read ? "" : "unread"}`;

            const top = document.createElement("div");
            top.className = "notif-item-top";

            const titleGroup = document.createElement("div");
            titleGroup.style.display = "flex";
            titleGroup.style.alignItems = "center";
            titleGroup.style.gap = "0.5rem";
            titleGroup.style.flexWrap = "wrap";

            const titleEl = document.createElement("strong");
            titleEl.textContent = `${n.title} • ${n.complaint_id}`;
            titleGroup.appendChild(titleEl);

            const urgBadge = document.createElement("span");
            urgBadge.className = `badge ${getUrgencyBadgeClass(n.urgency)}`;
            urgBadge.textContent = `${n.urgency.toUpperCase()} URGENCY`;
            titleGroup.appendChild(urgBadge);

            if (!n.is_read) {
                const newBadge = document.createElement("span");
                newBadge.className = "badge badge-progress";
                newBadge.textContent = "UNREAD";
                titleGroup.appendChild(newBadge);
            }

            const timeEl = document.createElement("span");
            timeEl.className = "helper-text";
            timeEl.style.marginTop = "0";
            timeEl.textContent = n.created_at;

            top.appendChild(titleGroup);
            top.appendChild(timeEl);
            card.appendChild(top);

            const metaLine = document.createElement("div");
            metaLine.style.fontSize = "0.86rem";
            metaLine.style.color = "#334155";
            metaLine.textContent = `Citizen: ${n.citizen_name} | Language: ${n.original_language} | Category: ${n.category} | Dept: ${n.department} | Location: ${n.location}`;
            card.appendChild(metaLine);

            const msgEl = document.createElement("p");
            msgEl.style.fontSize = "0.92rem";
            msgEl.style.margin = "0";
            msgEl.textContent = n.message;
            card.appendChild(msgEl);

            const actions = document.createElement("div");
            actions.className = "notif-item-actions";

            const detailsLink = document.createElement("a");
            detailsLink.href = `/details/${encodeURIComponent(n.complaint_id)}`;
            detailsLink.className = "btn btn-primary btn-sm";
            detailsLink.textContent = "View Complete Complaint";
            actions.appendChild(detailsLink);

            if (!n.is_read) {
                const readBtn = document.createElement("button");
                readBtn.type = "button";
                readBtn.className = "btn btn-ghost btn-sm";
                readBtn.textContent = "Mark as Read";
                readBtn.addEventListener("click", async () => {
                    await fetch(`/api/notifications/${n.notification_id}/read`, { method: "POST" });
                    await loadNotifications();
                });
                actions.appendChild(readBtn);
            }

            card.appendChild(actions);
            notificationsList.appendChild(card);
        });
    }

    markAllReadBtn.addEventListener("click", async () => {
        await fetch("/api/notifications/read-all", { method: "POST" });
        await loadNotifications();
    });

    async function refreshStatsAndRecent() {
        try {
            const response = await fetch("/api/stats");
            if (!response.ok) return;
            const data = await response.json();
            const s = data.stats;

            document.getElementById("statTotal").textContent = s.total;
            document.getElementById("statHigh").textContent = s.high_priority;
            document.getElementById("statMedium").textContent = s.medium_priority;
            document.getElementById("statLow").textContent = s.low_priority;
            document.getElementById("statPending").textContent = s.pending;
            document.getElementById("statInProgress").textContent = s.in_progress;
            document.getElementById("statResolved").textContent = s.resolved;
            document.getElementById("statRejected").textContent = s.rejected;

            renderDepartmentBreakdown(s.department_counts || []);
            renderLocalityBreakdown(s.locality_counts || []);
            renderRepeatedAreas(s.repeated_areas || [], s.window_days || 7);
            renderLatestActions(data.recent_actions || []);

            if (s.total !== lastTotalCount) {
                lastTotalCount = s.total;
                await loadComplaints();
                await loadRecentComplaints();
            }
        } catch (_err) {
            // Ignore transient polling failure
        }
    }

    function renderDepartmentBreakdown(deptCounts) {
        const container = document.getElementById("departmentBreakdownGrid");
        if (!container) return;
        container.innerHTML = "";
        if (deptCounts.length === 0) {
            const p = document.createElement("p");
            p.className = "helper-text";
            p.textContent = "No department records yet.";
            container.appendChild(p);
            return;
        }
        deptCounts.forEach((dc) => {
            const row = document.createElement("div");
            row.className = "compact-row";
            const name = document.createElement("strong");
            name.style.fontSize = "0.88rem";
            name.textContent = dc.department;
            const badges = document.createElement("span");
            badges.style.cssText = "display:flex;gap:0.4rem;align-items:center;";
            const totalB = document.createElement("span");
            totalB.className = "badge badge-lang";
            totalB.textContent = `${dc.total} Total`;
            const activeB = document.createElement("span");
            activeB.className = "badge badge-progress";
            activeB.textContent = `${dc.active} Active`;
            badges.append(totalB, activeB);
            row.append(name, badges);
            container.appendChild(row);
        });
    }

    function renderLocalityBreakdown(locCounts) {
        const container = document.getElementById("localityBreakdownGrid");
        if (!container) return;
        container.innerHTML = "";
        if (locCounts.length === 0) {
            const p = document.createElement("p");
            p.className = "helper-text";
            p.textContent = "No locality data recorded yet.";
            container.appendChild(p);
            return;
        }
        locCounts.forEach((lc) => {
            const row = document.createElement("div");
            row.className = "compact-row";
            const name = document.createElement("strong");
            name.style.fontSize = "0.88rem";
            name.textContent = lc.locality;
            const badges = document.createElement("span");
            badges.style.cssText = "display:flex;gap:0.4rem;align-items:center;";
            const totalB = document.createElement("span");
            totalB.className = "badge badge-lang";
            totalB.textContent = `${lc.total} Total`;
            const activeB = document.createElement("span");
            activeB.className = "badge badge-progress";
            activeB.textContent = `${lc.active} Active`;
            badges.append(totalB, activeB);
            row.append(name, badges);
            container.appendChild(row);
        });
    }

    function renderRepeatedAreas(areas, windowDays) {
        const container = document.getElementById("repeatedAreasGrid");
        if (!container) return;
        container.innerHTML = "";
        if (areas.length === 0) {
            const p = document.createElement("p");
            p.className = "helper-text";
            p.textContent = `No repeated local clusters within the last ${windowDays} days.`;
            container.appendChild(p);
            return;
        }
        areas.forEach((ra) => {
            const row = document.createElement("div");
            row.className = "compact-row";
            const left = document.createElement("div");
            const loc = document.createElement("strong");
            loc.style.fontSize = "0.88rem";
            loc.textContent = ra.locality;
            const cat = document.createElement("div");
            cat.className = "helper-text";
            cat.style.marginTop = "0";
            cat.textContent = ra.category;
            left.append(loc, cat);
            const cnt = document.createElement("span");
            cnt.className = "badge badge-high";
            cnt.textContent = `${ra.count} Reports`;
            row.append(left, cnt);
            container.appendChild(row);
        });
    }

    function renderLatestActions(actions) {
        const container = document.getElementById("latestActionsList");
        if (!container) return;
        container.innerHTML = "";
        if (actions.length === 0) {
            const p = document.createElement("p");
            p.className = "helper-text";
            p.textContent = "No admin actions recorded yet. Open a complaint to update status or remarks.";
            container.appendChild(p);
            return;
        }
        actions.forEach((act) => {
            const item = document.createElement("div");
            item.style.cssText = "padding:0.55rem 0.75rem;background:#f8fafc;border:1px solid #e2e8f0;border-radius:8px;font-size:0.86rem;";
            const top = document.createElement("div");
            top.style.cssText = "display:flex;justify-content:space-between;gap:0.5rem;flex-wrap:wrap;";
            const link = document.createElement("a");
            link.href = `/details/${encodeURIComponent(act.complaint_id)}`;
            link.style.fontWeight = "700";
            link.textContent = act.complaint_id;
            const dt = document.createElement("span");
            dt.className = "helper-text";
            dt.style.marginTop = "0";
            dt.textContent = act.changed_at;
            top.append(link, dt);

            const actText = document.createElement("div");
            actText.style.fontWeight = "600";
            actText.textContent = act.action_type;
            item.append(top, actText);

            if (act.admin_remarks) {
                const rem = document.createElement("div");
                rem.className = "helper-text";
                rem.style.marginTop = "0.15rem";
                rem.textContent = `Remarks: ${act.admin_remarks}`;
                item.appendChild(rem);
            }
            container.appendChild(item);
        });
    }

    async function loadRecentComplaints() {
        try {
            const response = await fetch("/api/complaints?limit=5");
            if (!response.ok) return;
            const data = await response.json();
            const items = data.complaints || [];
            recentGrid.innerHTML = "";
            items.forEach((rc) => {
                const card = document.createElement("div");
                card.className = "recent-card";

                const head = document.createElement("div");
                head.style.display = "flex";
                head.style.justifyContent = "space-between";
                head.style.alignItems = "center";

                const link = document.createElement("a");
                link.href = `/details/${encodeURIComponent(rc.complaint_id)}`;
                link.style.fontWeight = "700";
                link.textContent = rc.complaint_id;

                const urg = document.createElement("span");
                urg.className = `badge ${getUrgencyBadgeClass(rc.urgency)}`;
                urg.textContent = rc.urgency.toUpperCase();
                head.append(link, urg);

                const who = document.createElement("div");
                who.style.fontSize = "0.86rem";
                who.style.fontWeight = "600";
                who.textContent = `${rc.citizen_name} • ${rc.location}`;

                const prev = document.createElement("div");
                prev.className = "text-truncate";
                prev.style.fontSize = "0.85rem";
                prev.style.color = "#475569";
                prev.textContent = rc.english_translation || rc.original_text;

                const foot = document.createElement("div");
                foot.style.display = "flex";
                foot.style.justifyContent = "space-between";
                foot.style.alignItems = "center";
                foot.style.marginTop = "auto";

                const cat = document.createElement("span");
                cat.className = "badge badge-category";
                cat.textContent = rc.category;

                const viewBtn = document.createElement("a");
                viewBtn.href = `/details/${encodeURIComponent(rc.complaint_id)}`;
                viewBtn.className = "btn btn-secondary btn-sm";
                viewBtn.textContent = "View Details";

                foot.append(cat, viewBtn);
                card.append(head, who, prev, foot);
                recentGrid.appendChild(card);
            });
        } catch (_err) {
            // Keep existing recent strip
        }
    }

    async function loadComplaints() {
        const params = new URLSearchParams({
            search: filterSearch.value.trim(),
            urgency: filterUrgency.value,
            category: filterCategory.value,
            location: filterLocation ? filterLocation.value : "All",
            department: filterDepartment.value,
            status: filterStatus.value,
            date: filterDate.value,
            sort: filterSort ? filterSort.value : "newest"
        });

        try {
            const response = await fetch(`/api/complaints?${params.toString()}`);
            if (response.status === 401) {
                window.location.href = "/admin/login?next=/dashboard";
                return;
            }
            const data = await response.json();
            renderTable(data.complaints || []);
        } catch (_err) {
            tableBody.innerHTML =
                '<tr><td colspan="10" style="text-align:center;color:#b91c1c;padding:2rem;">Failed to load complaints.</td></tr>';
        }
    }

    function renderTable(complaints) {
        countBadge.textContent = `${complaints.length} record${complaints.length === 1 ? "" : "s"}`;
        tableBody.innerHTML = "";

        if (complaints.length === 0) {
            const emptyRow = document.createElement("tr");
            const emptyCell = document.createElement("td");
            emptyCell.colSpan = 10;
            emptyCell.style.textAlign = "center";
            emptyCell.style.padding = "2rem";
            emptyCell.style.color = "#475569";
            emptyCell.textContent = "No complaints match the selected filters.";
            emptyRow.appendChild(emptyCell);
            tableBody.appendChild(emptyRow);
            return;
        }

        complaints.forEach((c) => {
            const row = document.createElement("tr");

            const idCell = document.createElement("td");
            const idLink = document.createElement("a");
            idLink.href = `/details/${encodeURIComponent(c.complaint_id)}`;
            idLink.style.fontWeight = "700";
            idLink.textContent = c.complaint_id;
            idCell.appendChild(idLink);
            row.appendChild(idCell);

            const citizenCell = document.createElement("td");
            citizenCell.textContent = c.citizen_name || "Citizen";
            row.appendChild(citizenCell);

            const previewCell = document.createElement("td");
            const previewLink = document.createElement("a");
            previewLink.href = `/details/${encodeURIComponent(c.complaint_id)}`;
            previewLink.style.color = "inherit";
            previewLink.style.textDecoration = "none";
            const previewDiv = document.createElement("div");
            previewDiv.className = "text-truncate";
            previewDiv.title = "Click to read the complete complaint";
            previewDiv.textContent = c.english_translation || c.original_text;
            previewLink.appendChild(previewDiv);
            previewCell.appendChild(previewLink);
            row.appendChild(previewCell);

            const locCell = document.createElement("td");
            const locText = document.createElement("div");
            locText.style.fontSize = "0.86rem";
            locText.textContent = c.location || "Not specified";
            locCell.appendChild(locText);
            if (c.latitude !== null && c.latitude !== undefined && c.longitude !== null && c.longitude !== undefined) {
                const gpsTag = document.createElement("a");
                gpsTag.href = `https://www.openstreetmap.org/?mlat=${encodeURIComponent(c.latitude)}&mlon=${encodeURIComponent(c.longitude)}#map=17/${encodeURIComponent(c.latitude)}/${encodeURIComponent(c.longitude)}`;
                gpsTag.target = "_blank";
                gpsTag.rel = "noopener noreferrer";
                gpsTag.className = "badge badge-low";
                gpsTag.style.marginTop = "0.2rem";
                gpsTag.textContent = "GPS Map";
                locCell.appendChild(gpsTag);
            } else {
                const manTag = document.createElement("span");
                manTag.className = "badge badge-lang";
                manTag.style.marginTop = "0.2rem";
                manTag.textContent = c.location_source || "Manual";
                locCell.appendChild(manTag);
            }
            row.appendChild(locCell);

            const catCell = document.createElement("td");
            const catBadge = document.createElement("span");
            catBadge.className = "badge badge-category";
            catBadge.textContent = c.category;
            catCell.appendChild(catBadge);
            row.appendChild(catCell);

            const deptCell = document.createElement("td");
            deptCell.textContent = c.assigned_department;
            row.appendChild(deptCell);

            const urgCell = document.createElement("td");
            const urgBadge = document.createElement("span");
            urgBadge.className = `badge ${getUrgencyBadgeClass(c.urgency)}`;
            urgBadge.textContent = c.urgency.toUpperCase();
            urgCell.appendChild(urgBadge);
            row.appendChild(urgCell);

            const statusCell = document.createElement("td");
            const statusBadge = document.createElement("span");
            statusBadge.className = `badge ${getStatusBadgeClass(c.status)}`;
            statusBadge.textContent = c.status;
            statusCell.appendChild(statusBadge);
            row.appendChild(statusCell);

            const dateCell = document.createElement("td");
            dateCell.style.whiteSpace = "nowrap";
            dateCell.textContent = c.created_at;
            row.appendChild(dateCell);

            const actionCell = document.createElement("td");
            const viewBtn = document.createElement("a");
            viewBtn.href = `/details/${encodeURIComponent(c.complaint_id)}`;
            viewBtn.className = "btn btn-secondary btn-sm";
            viewBtn.textContent = "View Details";
            actionCell.appendChild(viewBtn);
            row.appendChild(actionCell);

            tableBody.appendChild(row);
        });
    }

    [filterUrgency, filterCategory, filterLocation, filterDepartment, filterStatus, filterDate, filterSort]
        .filter(Boolean)
        .forEach((el) => {
            el.addEventListener("change", loadComplaints);
        });

    filterSearch.addEventListener("input", () => {
        clearTimeout(searchTimer);
        searchTimer = setTimeout(loadComplaints, 250);
    });

    resetFiltersBtn.addEventListener("click", () => {
        filterSearch.value = "";
        filterUrgency.value = "All";
        filterCategory.value = "All";
        if (filterLocation) filterLocation.value = "All";
        filterDepartment.value = "All";
        filterStatus.value = "All";
        filterDate.value = "";
        if (filterSort) filterSort.value = "newest";
        loadComplaints();
    });

    loadNotifications();
    loadComplaints();

    // Auto-poll notifications and stats every 8 seconds without full page refresh
    setInterval(() => {
        loadNotifications();
        refreshStatsAndRecent();
    }, 8000);
}

/* ==========================================================================
   3. COMPLAINT DETAILS PAGE (Admin Action, Urgency/Dept Override, History)
   ========================================================================== */
function initDetailsPage() {
    const statusSelect = document.getElementById("detailStatusSelect");
    const categorySelect = document.getElementById("detailCategorySelect");
    const urgencySelect = document.getElementById("detailUrgencySelect");
    const departmentSelect = document.getElementById("detailDepartmentSelect");
    const remarksInput = document.getElementById("detailRemarksInput");
    const updateBtn = document.getElementById("updateDetailActionBtn");
    const feedbackEl = document.getElementById("detailUpdateFeedback");
    const statusBadge = document.getElementById("detailStatusBadge");
    const categoryBadge = document.getElementById("detailCategoryBadge");
    const categoryText = document.getElementById("detailCategoryText");
    const urgencyBadge = document.getElementById("detailUrgencyBadge");
    const departmentText = document.getElementById("detailDepartmentText");
    const urgencyReasonText = document.getElementById("detailUrgencyReasonText");
    const latestRemarksEl = document.getElementById("detailLatestRemarks");
    const updatedAtEl = document.getElementById("detailUpdatedAt");
    const historyTimeline = document.getElementById("complaintHistoryTimeline");

    if (!statusSelect || !updateBtn) return;

    function renderHistory(historyItems) {
        if (!historyTimeline) return;
        historyTimeline.innerHTML = "";
        historyItems.forEach((h) => {
            const item = document.createElement("div");
            item.className = "timeline-item";

            const head = document.createElement("div");
            head.className = "timeline-head";
            const actionStrong = document.createElement("strong");
            actionStrong.textContent = h.action_type;
            const metaSpan = document.createElement("span");
            metaSpan.className = "helper-text";
            metaSpan.style.marginTop = "0";
            metaSpan.textContent = `${h.changed_at} • by ${h.changed_by}`;
            head.append(actionStrong, metaSpan);

            const summary = document.createElement("div");
            summary.style.fontSize = "0.88rem";
            summary.style.color = "#475569";
            summary.textContent = `Status: ${h.previous_status} → ${h.new_status}` +
                (h.new_category ? ` • Category: ${h.new_category}` : "") +
                (h.new_urgency ? ` • Urgency: ${h.new_urgency.toUpperCase()}` : "") +
                (h.new_department ? ` • Dept: ${h.new_department}` : "");

            item.append(head, summary);

            if (h.admin_remarks) {
                const rem = document.createElement("div");
                rem.style.marginTop = "0.35rem";
                rem.style.fontSize = "0.92rem";
                rem.textContent = `Remarks: ${h.admin_remarks}`;
                item.appendChild(rem);
            }

            historyTimeline.appendChild(item);
        });
    }

    updateBtn.addEventListener("click", async () => {
        const complaintId = statusSelect.dataset.complaintId;
        const payload = {
            status: statusSelect.value,
            category: categorySelect ? categorySelect.value : undefined,
            urgency: urgencySelect.value,
            assigned_department: departmentSelect.value,
            admin_remarks: remarksInput.value.trim()
        };

        updateBtn.disabled = true;
        updateBtn.textContent = "Saving...";

        try {
            const response = await fetch(`/api/complaints/${encodeURIComponent(complaintId)}/action`, {
                method: "PATCH",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify(payload)
            });
            if (response.status === 401) {
                window.location.href = `/admin/login?next=/details/${encodeURIComponent(complaintId)}`;
                return;
            }
            const data = await response.json();

            if (!response.ok) {
                showNotice(feedbackEl, "alert-danger", data.error || "Failed to update complaint.");
                return;
            }

            const c = data.complaint;
            statusBadge.textContent = c.status;
            statusBadge.className = `badge ${getStatusBadgeClass(c.status)}`;
            if (categoryBadge) categoryBadge.textContent = c.category;
            if (categoryText) categoryText.textContent = c.category;
            urgencyBadge.textContent = `${c.urgency.toUpperCase()} URGENCY`;
            urgencyBadge.className = `badge ${getUrgencyBadgeClass(c.urgency)}`;
            const finalUrgText = document.getElementById("detailFinalUrgencyText");
            if (finalUrgText) finalUrgText.textContent = c.urgency.toUpperCase();
            departmentText.textContent = c.assigned_department;
            urgencyReasonText.textContent = c.urgency_reason;
            latestRemarksEl.textContent = c.admin_remarks || "No admin remarks added yet.";
            if (updatedAtEl && c.updated_at) updatedAtEl.textContent = c.updated_at;

            if (data.history) {
                renderHistory(data.history);
            }
            showNotice(feedbackEl, "alert-success", data.message);
        } catch (_err) {
            showNotice(feedbackEl, "alert-danger", "Network error while saving admin action.");
        } finally {
            updateBtn.disabled = false;
            updateBtn.textContent = "Save Admin Action & Update Status";
        }
    });
}

/* ==========================================================================
   Shared Helpers
   ========================================================================== */
function showNotice(element, alertClass, textContent, boldPrefix = "") {
    element.className = `alert ${alertClass}`;
    element.innerHTML = "";
    const wrapper = document.createElement("span");
    if (boldPrefix) {
        const strong = document.createElement("strong");
        strong.textContent = boldPrefix;
        wrapper.appendChild(strong);
    }
    wrapper.appendChild(document.createTextNode(textContent));
    element.appendChild(wrapper);
    element.classList.remove("hidden");
}

function getUrgencyBadgeClass(urgency) {
    if (urgency === "High") return "badge-high";
    if (urgency === "Medium") return "badge-medium";
    return "badge-low";
}

function getStatusBadgeClass(status) {
    if (status === "Resolved") return "badge-resolved";
    if (status === "In Progress") return "badge-progress";
    if (status === "Rejected") return "badge-rejected";
    return "badge-pending";
}
