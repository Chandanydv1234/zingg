package zingg.common.core.documenter;

import java.io.File;
import java.io.FileWriter;
import java.io.IOException;
import java.io.Writer;
import java.util.Map;

import freemarker.template.Configuration;
import freemarker.template.Template;
import freemarker.template.TemplateExceptionHandler;
import freemarker.template.Version;
import zingg.common.client.ClientOptions;
import zingg.common.client.arguments.model.IZArgs;
import zingg.common.client.ZinggClientException;
import zingg.common.client.util.ColName;
import zingg.common.core.context.IContext;
import zingg.common.core.executor.ZinggBase;

public abstract class DocumenterBase<S,D,R,C,T> extends ZinggBase<S,D,R,C,T>{
	private static final long serialVersionUID = 1L;
	protected static Configuration config;

	public DocumenterBase(IContext<S,D,R,C,T> context, IZArgs args, ClientOptions options) {
		super.context = context;
		setArgs(args);
		config = createConfigurationObject();
	}

	public Configuration getTemplateConfig() {
		if (config == null) {
			config = createConfigurationObject();
		}
		return config;
	}

	private Configuration createConfigurationObject() {
		/* ------------------------------------------------------------------------ */
		/* You should do this ONLY ONCE in the whole application life-cycle: */

		/* Create and adjust the configuration singleton */
		Configuration cfg = new Configuration(Configuration.VERSION_2_3_29);
		cfg.setClassForTemplateLoading(this.getClass(), "/");
		// cfg.setDirectoryForTemplateLoading(new File("/where/you/store/templates"));
		// Recommended settings for new projects:
		cfg.setDefaultEncoding("UTF-8");
		cfg.setTemplateExceptionHandler(TemplateExceptionHandler.RETHROW_HANDLER);
		cfg.setLogTemplateExceptions(false);
		cfg.setWrapUncheckedExceptions(true);
		cfg.setFallbackOnNullLoopVariable(false);
		cfg.setObjectWrapper(getRowWrapper(cfg.getIncompatibleImprovements()));
		cfg.setBooleanFormat("c");
		/* ------------------------------------------------------------------------ */
		/* You usually do these for MULTIPLE TIMES in the application life-cycle: */
		return cfg;
	}

	public void writeDocument(String template, Map<String, Object> root, String fileName)
			throws ZinggClientException {
		try {
			Configuration cfg = getTemplateConfig();
			Template temp = cfg.getTemplate(template);
			try (Writer file = getDocumentWriter(fileName)) {
				temp.process(root, file);
			}
		} catch (Exception e) {
			throw new ZinggClientException("Error while writing document " + fileName, e);
		}
	}

	/**
	 * Opens the writer for a document. The default writes to the local file system.
	 * Engines override this to write through their own file system, for example
	 * cloud storage or Databricks Volumes, where local file writes are not allowed.
	 */
	protected Writer getDocumentWriter(String fileName) throws IOException {
		return new FileWriter(new File(fileName));
	}

	public void checkAndCreateDir(String dirName) throws ZinggClientException {
		try {
			createDir(dirName);
		} catch (IOException e) {
			throw new ZinggClientException("Error while creating directory " + dirName, e);
		}
	}

	/**
	 * Creates the directory if it does not exist. The default uses the local file system.
	 */
	protected void createDir(String dirName) throws IOException {
		File directory = new File(dirName);
		if (!directory.exists()) {
			directory.mkdirs();
		}
	}

	public boolean isZColumn(String colName) {
		return colName.startsWith(ColName.COL_PREFIX);
	}

	public abstract RowWrapper<R> getRowWrapper(Version v) ;

	
}
