// Этот скрипт находит интерактивные элементы и вешает на них ID
(function() {
    // Удаляем старые метки
    document.querySelectorAll('.ai-label').forEach(el => el.remove());
    window.aiElements = {}; // Хранилище элементов

    let idCounter = 1;
    
    function isVisible(el) {
        const rect = el.getBoundingClientRect();
        return rect.width > 0 && rect.height > 0 && 
               rect.top >= 0 && rect.left >= 0 &&
               rect.bottom <= (window.innerHeight || document.documentElement.clientHeight) &&
               rect.right <= (window.innerWidth || document.documentElement.clientWidth);
    }

    // Собираем инпуты, кнопки и ссылки
    const selectors = [
        "input", "textarea", "button", "select", "a[href]", 
        "[role='button']", "[role='link']", "[role='searchbox']",
        "[tabindex]:not([tabindex='-1'])"
    ];

    const elements = document.querySelectorAll(selectors.join(","));

    elements.forEach(el => {
        if (!isVisible(el)) return;
        
        // Генерируем ID
        const aiId = idCounter++;
        el.dataset.aiId = aiId;
        window.aiElements[aiId] = el;

        // Рисуем метку
        const rect = el.getBoundingClientRect();
        const label = document.createElement("div");
        label.className = "ai-label";
        label.textContent = aiId;
        Object.assign(label.style, {
            position: "absolute",
            top: (window.scrollY + rect.top) + "px",
            left: (window.scrollX + rect.left) + "px",
            background: "#ff0000",
            color: "white",
            padding: "2px 5px",
            fontSize: "12px",
            fontWeight: "bold",
            zIndex: "10000",
            pointerEvents: "none",
            border: "1px solid white",
            borderRadius: "3px"
        });
        document.body.appendChild(label);
        
        // Подсвечиваем сам элемент
        el.style.outline = "2px solid #ff0000";
    });

    return idCounter - 1; // Возвращаем кол-во найденных элементов
})();