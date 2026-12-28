# frozen_string_literal: true
#
# set_pdf_access.rb -- set who can open the PDF (reference_documents.access) for the references named in a list,
# and nothing else. Run by pdfs/run_pdf_access.sh (check, one, the rest, verify). Env:
#   PDF_DIR  folder below /app with list.tsv (first column reference_id, second year; one header line)
#   ACCESS   by_age | always_free | always_sign_in
#   MODE     check (default; writes nothing) | write | verify (writes nothing; counts what is stored)
#   ONLY     reference ids, comma separated: only these rows
# Rejected: no such reference, or its year is not the year of the list. Held: no PDF stored by AntCat (nothing to set).
# Versions are kept (AntCatBot, one request_uuid); no activity per reference, to keep the feed readable.
# Rollback: the same list with ACCESS=by_age (each old value is in the log).

MODE = ENV.fetch('MODE', 'check')
abort 'MODE must be check, write or verify' unless %w[check write verify].include?(MODE)
ACCESS = ENV.fetch('ACCESS')
abort "ACCESS #{ACCESS} is not known" unless ReferenceDocument::ACCESS_LABELS.key?(ACCESS)
DIR = Rails.root.join(ENV.fetch('PDF_DIR'))
ONLY = ENV['ONLY'].to_s.split(',').map(&:strip).reject(&:empty?)

bot = User.find_by!(name: 'AntCatBot')
uuid = SecureRandom.uuid
RequestStore.store[:current_request_uuid] = uuid
PaperTrail.request.whodunnit = bot.id.to_s

rows = File.readlines(DIR.join('list.tsv'), chomp: true).drop(1).reject(&:empty?).map { |l| l.split("\t") }
abort 'a reference is in the list twice' if rows.map(&:first).uniq.size != rows.size
rows = rows.select { |r| ONLY.include?(r[0]) } if ONLY.any?
abort 'no rows to do' if rows.empty?
puts "MODE=#{MODE} ACCESS=#{ACCESS} request_uuid=#{uuid} rows=#{rows.size}"

counts = Hash.new(0)
log_path = DIR.join("access_#{MODE}_#{uuid}.tsv")
File.open(log_path, 'w') do |log|
  log.puts %w[result reference_id document_id old_access detail].join("\t")
  rows.each do |rid, year|
    document = nil
    old = nil
    result, detail =
      begin
        ref = Reference.find_by(id: rid)
        document = ref&.document
        old = document&.access
        if ref.nil?
          ['rejected', 'no such reference']
        elsif ref.year.to_s != year.to_s
          ['rejected', "year is #{ref.year}, the list says #{year}"]
        elsif document.nil? || document.file_file_name.blank?
          ['held', 'no PDF stored by AntCat']
        elsif old == ACCESS
          ['already', '']
        elsif MODE == 'check'
          ['would_set', '']
        elsif MODE == 'verify'
          ['different', '']
        else
          document.update!(access: ACCESS)
          ReferenceDocument.find(document.id).access == ACCESS ? ['set', ''] : ['error', 'not stored']
        end
      rescue StandardError => e
        ['error', "#{e.class}: #{e.message}".tr("\t\n", '  ')[0, 300]]
      end
    counts[result] += 1
    log.puts [result, rid, document&.id, old, detail].join("\t")
    puts "  #{result}\t#{rid}\t#{detail}" if %w[rejected held different error].include?(result)
    if result == 'error'
      puts 'STOPPED at the first error; nothing further was done'
      break
    end
  end
end
puts "totals: #{counts.sort.map { |k, v| "#{k}=#{v}" }.join(' ')}"
puts "in AntCat now: #{ReferenceDocument.group(:access).count.sort.map { |k, v| "#{k}=#{v}" }.join(' ')}"
