import { app } from "../../scripts/app.js";

app.registerExtension({
    name: "MagikBackgroundBuilder.LayoutFix",
    async beforeRegisterNodeDef(nodeType, nodeData, app) {
        if (nodeData.name !== "Magik.BackgroundBuilder") return;

        const onNodeCreated = nodeType.prototype.onNodeCreated;
        nodeType.prototype.onNodeCreated = function () {
            onNodeCreated?.apply(this, arguments);

            const PANEL_HEIGHT = 380; // Optimized layout footprint without the old row

            // 1. Hide the widgets this panel replaces. Verified against
            // comfyui_frontend_package 1.59.15: the frontend has no native
            // hidden-widget support, so the zero computeSize is what actually
            // removes them; the "hidden" type marker is a pack-side convention.
            // They must keep participating in workflow serialization (the DOM
            // widget below restores their values), so never remove the widgets.
            const toHide = ["location_type", "how_many", "include_location"];
            this.widgets.forEach(w => {
                if (toHide.includes(w.name)) {
                    w.type = "hidden";
                    w.computeSize = () => [0, 0];
                }
            });

            const fixWidget = this.widgets.find(w => w.name === "fix");
            const randomTextWidget = this.widgets.find(w => w.name === "random_text");
            const typeWidget = this.widgets.find(w => w.name === "location_type");
            const countWidget = this.widgets.find(w => w.name === "how_many");
            const includeWidget = this.widgets.find(w => w.name === "include_location");

            const getPresetName = () => {
                const val = fixWidget.value || "";
                const firstToken = val.split(/[,\n]/)[0].trim();
                return firstToken;
            };

            // 2. Create the JS Panel
            const mainPanel = document.createElement("div");
            mainPanel.style.cssText = `
            display: flex;
            flex-direction: column;
            gap: 16px;
            padding: 24px;
            background: #181818;
            border-top: 2px solid #444;
            box-sizing: border-box;
            width: 100%;
            height: ${PANEL_HEIGHT}px;
            position: absolute;
            bottom: 0;
            left: 0;
            z-index: 10;
            `;

            // Row 1: How Many (Input) + Count (Tool)
            const row1 = document.createElement("div");
            row1.style.cssText = "display: flex; align-items: center; gap: 20px;";

            const howManyLabel = document.createElement("span");
            howManyLabel.textContent = "How Many:";
            howManyLabel.style.fontSize = "36px";
            howManyLabel.style.color = "#ccc";

            const howManyInput = document.createElement("input");
            howManyInput.type = "number";
            howManyInput.value = countWidget.value;
            howManyInput.style.cssText = "width: 120px; background: #222; color: #fff; border: 2px solid #444; font-size: 36px; padding: 10px; border-radius: 6px;";

            // Single source of truth for the pick count: the hidden widget owns
            // the value; this helper keeps the DOM input in sync and notifies
            // listeners, clamped to the schema range 1-50.
            const setHowMany = (value) => {
                const v = Math.max(1, Math.min(50, parseInt(value, 10) || 1));
                countWidget.value = v;
                howManyInput.value = v;
                if (countWidget.callback) countWidget.callback(v);
            };

            howManyInput.oninput = () => setHowMany(howManyInput.value);

            const countBtn = document.createElement("button");
            countBtn.textContent = "🔢 Count";
            countBtn.style.cssText = "background: #333; color: #eee; border: 2px solid #555; cursor: pointer; padding: 10px 20px; border-radius: 6px; font-size: 32px; margin-left: auto;";

            const countDisplay = document.createElement("span");
            countDisplay.textContent = "0";
            countDisplay.style.cssText = "font-size: 36px; color: #888; min-width: 50px; text-align: right;";

            // Mirror of the backend's `keyword N` suffix parsing: a trailing
            // whitespace + digits weights a keyword, it does not name it.
            const keywordOf = (token) => {
                const m = token.match(/^(.*\S)\s+\d+$/);
                return m ? m[1] : token;
            };

            countBtn.title = "Distinct keywords available for selection (ignores `keyword N` weights)";
            countBtn.onclick = () => {
                const rt = randomTextWidget.value || "";
                const tokens = rt.split(',').map(k => k.trim()).filter(k => k !== "");
                countDisplay.textContent = String(new Set(tokens.map(keywordOf)).size);
            };

            row1.appendChild(howManyLabel);
            row1.appendChild(howManyInput);
            row1.appendChild(countBtn);
            row1.appendChild(countDisplay);

            // Row 2: Location Toggle Button with nested inner status icon toggle
            const row2 = document.createElement("div");
            row2.style.cssText = "display: flex; gap: 20px;";

            const toggleContainer = document.createElement("div");
            toggleContainer.style.cssText = "flex: 1; position: relative; height: 85px;";

            const toggleBtn = document.createElement("button");
            toggleBtn.style.cssText = "width: 100%; height: 100%; background: #2a2a2a; border-radius: 8px; font-size: 36px; font-weight: bold; cursor: pointer; text-align: center; padding-top: 8px;";
            
            const innerStateBtn = document.createElement("button");
            innerStateBtn.style.cssText = `
                position: absolute;
                top: 6px;
                right: 6px;
                height: 28px;
                padding: 0 8px;
                font-size: 14px;
                font-weight: bold;
                border-radius: 4px;
                cursor: pointer;
                border: none;
                z-index: 15;
                box-shadow: 0 1px 4px rgba(0,0,0,0.4);
            `;

            const updateToggle = () => {
                const isIndoors = typeWidget.value === "indoors";
                toggleBtn.textContent = typeWidget.value.toUpperCase();
                toggleBtn.style.border = isIndoors ? "2px solid #4CAF50" : "2px solid #FF9800";
                toggleBtn.style.color = isIndoors ? "#4CAF50" : "#FF9800";

                if (includeWidget.value) {
                    innerStateBtn.textContent = "✓ Include";
                    innerStateBtn.style.background = "#2e7d32";
                    innerStateBtn.style.color = "#fff";
                    toggleBtn.style.opacity = "1.0";
                } else {
                    innerStateBtn.textContent = "✕ Ignore";
                    innerStateBtn.style.background = "#c62828";
                    innerStateBtn.style.color = "#fff";
                    toggleBtn.style.opacity = "0.4";
                }
            };

            toggleBtn.onclick = () => {
                typeWidget.value = typeWidget.value === "indoors" ? "outdoors" : "indoors";
                updateToggle();
                if (typeWidget.callback) typeWidget.callback(typeWidget.value);
            };

            innerStateBtn.onclick = (e) => {
                e.stopPropagation();
                includeWidget.value = !includeWidget.value;
                updateToggle();
                if (includeWidget.callback) includeWidget.callback(includeWidget.value);
            };

            toggleContainer.appendChild(toggleBtn);
            toggleContainer.appendChild(innerStateBtn);
            row2.appendChild(toggleContainer);

            // Row 3: Preset Configuration Tools (Save / Load)
            const row3 = document.createElement("div");
            row3.style.cssText = "display: flex; gap: 20px;";

            const savePresetBtn = document.createElement("button");
            savePresetBtn.textContent = "💾 Save Preset";
            savePresetBtn.style.cssText = "flex: 1; height: 85px; background-color: #2e7d32; color: white; border: none; border-radius: 8px; font-weight: bold; cursor: pointer; font-size: 32px;";
            
            savePresetBtn.onclick = () => {
                const name = getPresetName();
                if(!name) {
                    alert("Please type a valid location/keyword first in the Fix text box to name your preset!");
                    return;
                }

                const sendSaveRequest = (isOverwrite = false) => {
                    const payload = {
                        preset_name: name,
                        fix: fixWidget.value,
                        random_text: randomTextWidget.value,
                        how_many: countWidget.value,
                        location_type: typeWidget.value,
                        include_location: includeWidget.value,
                        overwrite: isOverwrite
                    };

                    fetch('/magik_background_builder/save_preset', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify(payload)
                    }).then(res => res.json()).then(data => {
                        if (data.status === "exists") {
                            if (confirm(`⚠️ Warning: A preset named "${name}" already exists.\n\nDo you want to overwrite it?`)) {
                                sendSaveRequest(true);
                            }
                        } else if (data.status === "success") {
                            savePresetBtn.style.backgroundColor = "#4caf50";
                            setTimeout(() => savePresetBtn.style.backgroundColor = "#2e7d32", 300);
                        } else {
                            alert("Error saving preset: " + data.message);
                        }
                    });
                };

                sendSaveRequest(false);
            };

            const loadPresetBtn = document.createElement("button");
            loadPresetBtn.textContent = "📂 Load Preset";
            loadPresetBtn.style.cssText = "flex: 1; height: 85px; background-color: #37474f; color: white; border: none; border-radius: 8px; font-weight: bold; cursor: pointer; font-size: 32px;";
            
            loadPresetBtn.onclick = (e) => {
                e.stopPropagation();

                fetch('/magik_background_builder/list_presets')
                    .then(res => res.json())
                    .then(data => {
                        if (data.status !== "success" || !data.presets.length) {
                            alert("No saved presets found in the presets folder.");
                            return;
                        }

                        const oldDropdown = document.getElementById("bg-preset-dropdown");
                        if (oldDropdown) oldDropdown.remove();

                        const dropdown = document.createElement("div");
                        dropdown.id = "bg-preset-dropdown";
                        dropdown.style.cssText = `
                            position: fixed;
                            background: #222222;
                            border: 2px solid #444;
                            border-radius: 8px;
                            max-height: 300px;
                            overflow-y: auto;
                            width: 260px;
                            z-index: 10000;
                            box-shadow: 0px 4px 12px rgba(0,0,0,0.5);
                        `;

                        const rect = loadPresetBtn.getBoundingClientRect();
                        dropdown.style.top = `${rect.top - Math.min(300, (data.presets.length * 50)) - 10}px`;
                        dropdown.style.left = `${rect.left}px`;
                        dropdown.style.width = `${rect.width}px`;

                        data.presets.forEach(pName => {
                            const item = document.createElement("div");
                            item.textContent = pName;
                            item.style.cssText = `
                                padding: 12px 16px;
                                cursor: pointer;
                                color: #eee;
                                font-size: 24px;
                                border-bottom: 1px solid #333;
                                transition: background 0.2s;
                            `;
                            
                            item.onmouseover = () => item.style.background = "#333";
                            item.onmouseout = () => item.style.background = "transparent";
                            
                            item.onclick = (evt) => {
                                evt.stopPropagation();
                                
                                fetch('/magik_background_builder/load_preset', {
                                    method: 'POST',
                                    headers: { 'Content-Type': 'application/json' },
                                    body: JSON.stringify({ preset_name: pName })
                                }).then(res => res.json()).then(resData => {
                                    if (resData.status === "success" && resData.data) {
                                        const d = resData.data;
                                        fixWidget.value = d.fix || "";
                                        randomTextWidget.value = d.random_text || "";
                                        typeWidget.value = d.location_type || "indoors";
                                        includeWidget.value = d.include_location !== undefined ? d.include_location : true;

                                        setHowMany(d.how_many);
                                        updateToggle();

                                        if (fixWidget.callback) fixWidget.callback(fixWidget.value);
                                        if (randomTextWidget.callback) randomTextWidget.callback(randomTextWidget.value);
                                        if (includeWidget.callback) includeWidget.callback(includeWidget.value);
                                        
                                        loadPresetBtn.style.backgroundColor = "#00bcd4";
                                        setTimeout(() => loadPresetBtn.style.backgroundColor = "#37474f", 300);
                                    }
                                    dropdown.remove();
                                });
                            };
                            dropdown.appendChild(item);
                        });

                        document.body.appendChild(dropdown);

                        const closeDropdown = () => {
                            dropdown.remove();
                            document.removeEventListener("click", closeDropdown);
                        };
                        setTimeout(() => document.addEventListener("click", closeDropdown), 10);
                    });
            };

            row3.appendChild(savePresetBtn);
            row3.appendChild(loadPresetBtn);

            mainPanel.appendChild(row1);
            mainPanel.appendChild(row2);
            mainPanel.appendChild(row3);

            this.addDOMWidget("custom_panel", "container", mainPanel, {
                getValue() {
                    return {
                        how_many: countWidget.value,
                        location_type: typeWidget.value,
                        include_location: includeWidget.value
                    };
                },
                setValue(value) {
                    if (value && typeof value === 'object') {
                        if (value.how_many !== undefined) setHowMany(value.how_many);
                        if (value.location_type !== undefined) {
                            typeWidget.value = value.location_type;
                        }
                        if (value.include_location !== undefined) {
                            includeWidget.value = value.include_location;
                        }
                        updateToggle();
                    }
                }
            });

            const originalCountCallback = countWidget.callback;
            countWidget.callback = function(value) {
                howManyInput.value = value;
                if (originalCountCallback) originalCountCallback.apply(this, arguments);
            };

            const originalTypeCallback = typeWidget.callback;
            typeWidget.callback = function(value) {
                updateToggle();
                if (originalTypeCallback) originalTypeCallback.apply(this, arguments);
            };

            const originalIncludeCallback = includeWidget.callback;
            includeWidget.callback = function(value) {
                updateToggle();
                if (originalIncludeCallback) originalIncludeCallback.apply(this, arguments);
            };

            this.updateLayout = function(size) {
                if (!size) size = this.size;
                const availableHeight = size[1] - PANEL_HEIGHT - 60; 
                const textAreaHeight = Math.max(80, availableHeight / 2);

                this.widgets.forEach(w => {
                    if (toHide.includes(w.name)) {
                        w.computeSize = () => [0, 0];
                    } else if (w.type === "customtext" || w.element?.tagName === "TEXTAREA") {
                        if (w.element) {
                            w.element.style.height = `${textAreaHeight}px`;
                            w.element.style.maxHeight = `${textAreaHeight}px`;
                        }
                    }
                });
            };

            this.size = [600, 960];
            updateToggle();
            this.updateLayout(this.size);
        };

        const onResize = nodeType.prototype.onResize;
        nodeType.prototype.onResize = function (size) {
            onResize?.apply(this, arguments);
            if (this.updateLayout) {
                this.updateLayout(size);
            }
        };
    }
});
