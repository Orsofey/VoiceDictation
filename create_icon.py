"""Создать иконку для приложения"""

from PIL import Image, ImageDraw

def create_icon():
    # Размеры для разных форматов
    sizes = [(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)]
    images = []
    
    for size in sizes:
        # Создать изображение с прозрачностью
        img = Image.new('RGBA', size, (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        
        # Фон - градиент (симулируем)
        bg_color = (26, 26, 46)  # #1a1a2e
        accent_color = (233, 69, 96)  # #e94560
        
        # Рисуем круглый фон
        padding = size[0] // 8
        draw.ellipse(
            [padding, padding, size[0]-padding, size[1]-padding],
            fill=bg_color,
            outline=accent_color,
            width=max(1, size[0] // 32)
        )
        
        # Рисуем микрофон
        center_x = size[0] // 2
        center_y = size[1] // 2
        radius = size[0] // 5
        
        # Головка микрофона (круг)
        head_y = center_y - radius // 3
        draw.ellipse(
            [center_x - radius//2, head_y - radius//2, 
             center_x + radius//2, head_y + radius//2],
            outline=accent_color,
            width=max(2, size[0] // 16)
        )
        
        # Стержень
        line_width = max(2, size[0] // 20)
        draw.line(
            [center_x, head_y + radius//2, center_x, center_y + radius//2],
            fill=accent_color,
            width=line_width
        )
        
        # Ножка (горизонтальная линия)
        base_width = radius
        draw.line(
            [center_x - base_width//2, center_y + radius//2, 
             center_x + base_width//2, center_y + radius//2],
            fill=accent_color,
            width=line_width
        )
        
        # Дуга снизу
        draw.arc(
            [center_x - radius, head_y - radius//2, 
             center_x + radius, head_y + radius*3//2],
            start=0, end=180,
            fill=accent_color,
            width=line_width
        )
        
        images.append(img)
    
    # Сохранить как ICO
    images[0].save('icon.ico', sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)])
    print("Иконка создана: icon.ico")
    
    # Сохранить как PNG для README
    images[1].save('icon.png')
    print("Иконка создана: icon.png")

if __name__ == '__main__':
    create_icon()
