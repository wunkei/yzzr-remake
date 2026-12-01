import java.io.FileInputStream;
import java.nio.file.Files;
import java.nio.file.Path;
import javax.imageio.ImageIO;
import com.jpexs.decompiler.flash.SWF;
import com.jpexs.decompiler.flash.tags.DefineSpriteTag;
import com.jpexs.decompiler.flash.types.RECT;
import com.jpexs.decompiler.flash.exporters.commonshape.Matrix;

/** Render a modified Head timeline inside the unchanged original player bounds. */
public class RenderPlayerFrames {
    public static void main(String[] args) throws Exception {
        SWF original;
        try (var stream = new FileInputStream(args[0])) {
            original = new SWF(stream, true);
        }
        RECT bounds = ((DefineSpriteTag) original.getCharacter(248)).getRect();
        SWF modified;
        try (var stream = new FileInputStream(args[1])) {
            modified = new SWF(stream, true);
        }
        DefineSpriteTag player = (DefineSpriteTag) modified.getCharacter(248);
        Path destination = Path.of(args[2]);
        Files.createDirectories(destination);
        for (String value : args[3].split(",")) {
            int frame = Integer.parseInt(value);
            // Head's original placement matrix and display depth stay intact.
            // The original RECT also keeps identical antialiasing pixel phase.
            var image = SWF.frameToImageGet(player.getTimeline(), frame - 1, frame - 1,
                null, 0, bounds, new Matrix(), null, null, 1.0, true, 0);
            if (!ImageIO.write(image.getBufferedImage(), "png", destination.resolve(frame + ".png").toFile())) {
                throw new IllegalStateException("No PNG writer available");
            }
        }
        System.out.printf(java.util.Locale.ROOT,
            "{\"source_rect_twips\":[%d,%d,%d,%d],\"size\":[%d,%d],\"origin\":[%.2f,%.2f]}%n",
            bounds.Xmin, bounds.Xmax, bounds.Ymin, bounds.Ymax,
            (int)Math.ceil(bounds.getWidth() / 20.0), (int)Math.ceil(bounds.getHeight() / 20.0),
            -bounds.Xmin / 20.0, -bounds.Ymin / 20.0);
    }
}
